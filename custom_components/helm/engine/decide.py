"""The decision engine: one snapshot in, one decision out.

Order of work, as decided in ADR-001:
1. Measure the solar surplus left after the loads Helm does not control.
2. Share it: heating first (in heating season), then the battery, then the
   water heater. Radiator Orchestrator steers the heating, the VMC heater
   included: its draw is a load Helm does not control.
3. Decide each device (water heater, battery).
4. Share the power limit (5.2 kW by day, 6 kW at night): battery and water
   heater first, the radiators get what is left.

Rules R1-R12 refer to the ADR. R6 (summer night discharge) and the variable
charge target of R1 need a solar forecast: they belong to v2. R12 (fallback
when the engine stops) lives in Home Assistant, not here.
"""

from __future__ import annotations

import math
from dataclasses import replace
from datetime import datetime, timedelta

from .boiler import decide_boiler
from .model import (
    Alert,
    Allocation,
    BatteryMode,
    BatteryOrder,
    Decision,
    Memory,
    RelayOrder,
    Rule,
    Settings,
    Snapshot,
)
from .tariff import (
    PriceSlot,
    TariffProvider,
    cheapest_offpeak_price,
    current_slot,
    grid_charge_pays,
    next_offpeak_slot,
    next_peak_block,
)


def _minutes(delta: timedelta) -> float:
    return delta.total_seconds() / 60


# --- Meter ----------------------------------------------------------------------


def read_meter(snap: Snapshot, settings: Settings, mem: Memory) -> tuple[Snapshot, Memory]:
    """Bridge short meter dropouts and keep the average demand of the house.

    The demand is held rather than the grid power: the Zendure stops when it
    loses the meter, which moves the grid power but not the house.
    """
    now = snap.now
    recent = mem.demand_at is not None and _minutes(now - mem.demand_at) <= settings.meter_hold_min
    if snap.grid_power is None:
        if recent and mem.demand is not None:
            snap = replace(snap, grid_power=mem.demand + snap.battery.power)
        return snap, mem
    demand = snap.grid_power - snap.battery.power
    average = mem.demand_average
    if average is None or mem.demand is None or mem.demand_at is None:
        average = demand
    elif recent:
        # The previous reading held until this one; older gaps are not counted.
        weight = 1 - math.exp(-max(0.0, _minutes(now - mem.demand_at)) / settings.demand_average_min)
        average += (mem.demand - average) * weight
    return snap, replace(mem, demand=demand, demand_at=now, demand_average=average)


# --- Surplus --------------------------------------------------------------------


def boiler_load_now(snap: Snapshot, settings: Settings) -> float:
    b = snap.boiler
    if b is None or not b.relay_on or b.heating is False:
        return 0.0
    return b.power or settings.boiler_power


def solar_surplus(snap: Snapshot, settings: Settings) -> float:
    """Sun left once the loads Helm does not steer are served (W, >= 0).

    The battery charge and the steerable loads running now count as surplus
    that can be given to someone else: the solar power itself cancels out.
    """
    if snap.grid_power is None:
        return 0.0
    total = (
        -snap.grid_power
        + snap.battery.power
        + boiler_load_now(snap, settings)
        + snap.radiators_power
    )
    return max(0.0, total)


def base_load(snap: Snapshot, settings: Settings) -> float:
    """House draw without the battery and the steered loads (W)."""
    if snap.grid_power is None:
        return 0.0
    load = (
        snap.grid_power
        - snap.battery.power
        - boiler_load_now(snap, settings)
        - snap.radiators_power
    )
    if snap.solar_power is not None:
        load += snap.solar_power
    return max(0.0, load)


def battery_absorbable(snap: Snapshot, settings: Settings) -> float:
    return settings.charge_power if snap.battery.soc < settings.soc_max - 0.5 else 0.0


def is_expensive_peak(slot: PriceSlot | None, slots: list[PriceSlot], snap: Snapshot, settings: Settings) -> bool:
    """A peak worth filling the battery from the grid for (a red day with Tempo)."""
    if slot is None or not slot.peak:
        return False
    cheapest = cheapest_offpeak_price(slots)
    if cheapest is None:
        return False
    return grid_charge_pays(
        cheapest, slot.price, snap.battery.round_trip_efficiency, settings.wear_cost, settings.min_margin
    )


# --- Battery --------------------------------------------------------------------


def charge_start(
    snap: Snapshot, settings: Settings, target: float, peak_start: datetime, earliest: datetime
) -> datetime:
    """R9: start late enough to end about one hour before the peak."""
    span = max(1.0, settings.soc_max - settings.soc_min)
    missing = max(0.0, target - snap.battery.soc) / span * snap.battery.usable_capacity_kwh
    grid_kwh = missing / max(0.5, snap.battery.charge_efficiency)
    hours = grid_kwh / (settings.charge_power / 1000) + settings.charge_finish_margin_h
    return max(earliest, peak_start - timedelta(hours=hours))


def _order(settings: Settings, mode: BatteryMode, rule: Rule, reason: str, **kw) -> BatteryOrder:
    kw.setdefault("soc_min", settings.soc_min)
    kw.setdefault("soc_max", settings.soc_max)
    return BatteryOrder(mode=mode, rule=rule, reason=reason, **kw)


def decide_battery_offpeak(
    snap: Snapshot, settings: Settings, mem: Memory, slot: PriceSlot, slots: list[PriceSlot]
) -> tuple[BatteryOrder, Memory]:
    now = snap.now
    block = next_peak_block(slots, now)
    hold = _order(settings, BatteryMode.SMART_CHARGE_ONLY, Rule.R3_NIGHT_HOLD, "night: keep the charge for the peak")
    if not block:
        return hold, replace(mem, charging_for=None, charging_since=None)
    peak_start = block[0].start
    sell = max(s.price for s in block)
    eff = snap.battery.round_trip_efficiency
    if not grid_charge_pays(slot.price, sell, eff, settings.wear_cost, settings.min_margin):
        return hold, replace(mem, charging_for=None, charging_since=None)

    target = settings.charge_target_soc
    certain = all(s.certain for s in block)
    why = f"peak at {sell:.4f} €/kWh{'' if certain else ' (colour not published, assumed)'}"
    start = charge_start(snap, settings, target, peak_start, slot.start)

    if mem.charge_done_for == peak_start:
        return _order(settings, BatteryMode.SMART_CHARGE_ONLY, Rule.R1_GRID_CHARGE, f"charged for {why}"), mem
    if snap.battery.soc >= target - 0.5:
        mem = replace(mem, charge_done_for=peak_start, charging_for=None, charging_since=None)
        return _order(settings, BatteryMode.SMART_CHARGE_ONLY, Rule.R1_GRID_CHARGE, f"charged for {why}"), mem
    if mem.charging_for == peak_start or now >= start:
        if mem.charging_for != peak_start:
            mem = replace(mem, charging_for=peak_start, charging_since=now)
        order = _order(
            settings,
            BatteryMode.QUICK_CHARGE,
            Rule.R1_GRID_CHARGE,
            f"grid charge to {target:.0f} % for {why}",
            charge_power=settings.charge_power,
            charge_start=start,
        )
        return order, mem
    order = _order(
        settings,
        BatteryMode.SMART_CHARGE_ONLY,
        Rule.R9_WAIT_FOR_START,
        f"grid charge planned at {start:%H:%M} for {why}",
        charge_start=start,
    )
    return order, mem


def decide_battery_peak(
    snap: Snapshot,
    settings: Settings,
    mem: Memory,
    slot: PriceSlot,
    slots: list[PriceSlot],
    expensive_now: bool,
    boiler_on_solar: bool,
) -> tuple[BatteryOrder, Memory]:
    now = snap.now
    mem = replace(mem, charging_for=None, charging_since=None)
    if expensive_now:
        lo, hi = (
            (settings.expensive_soc_min, settings.expensive_soc_max)
            if settings.expensive_wide_range
            else (settings.soc_min, settings.soc_max)
        )
        return (
            _order(
                settings,
                BatteryMode.SMART_MATCHING,
                Rule.R2_EXPENSIVE_PEAK,
                f"expensive peak ({slot.price:.4f} €/kWh): discharge",
                soc_min=lo,
                soc_max=hi,
            ),
            replace(mem, priority_discharge_active=True, priority_discharge_pending_since=None),
        )

    tonight = next_offpeak_slot(slots, now)
    after = next_peak_block(slots, now)
    if tonight is not None and after and all(s.certain for s in after):
        sell = max(s.price for s in after)
        if grid_charge_pays(
            tonight.price, sell, snap.battery.round_trip_efficiency, settings.wear_cost, settings.min_margin
        ):
            return (
                _order(
                    settings,
                    BatteryMode.SMART_CHARGE_ONLY,
                    Rule.R5_KEEP_FOR_EXPENSIVE,
                    "expensive peak tomorrow: keep the sun for it",
                ),
                mem,
            )

    if boiler_on_solar:
        return (
            _order(
                settings,
                BatteryMode.SMART_CHARGE_ONLY,
                Rule.BOILER_ON_SOLAR,
                "water heater on solar: do not empty the battery into it",
            ),
            mem,
        )

    if settings.priority_discharge_w > 0 and mem.demand_average is not None:
        demand = mem.demand_average
        active = mem.priority_discharge_active
        if snap.grid_power is None:
            wanted = active  # no meter: keep the last choice
        elif active:
            wanted = demand >= settings.priority_discharge_w - settings.priority_discharge_hysteresis_w
        else:
            wanted = demand >= settings.priority_discharge_w
        pending = None
        if wanted != active:
            pending = mem.priority_discharge_pending_since or now
            if _minutes(now - pending) >= settings.priority_discharge_confirm_min:
                active, pending = wanted, None
        mem = replace(mem, priority_discharge_active=active, priority_discharge_pending_since=pending)
        if not active:
            return (
                _order(
                    settings,
                    BatteryMode.SMART_CHARGE_ONLY,
                    Rule.R10_LOW_DEMAND,
                    f"house draws {demand:.0f} W on average: too little to discharge efficiently",
                ),
                mem,
            )

    return (
        _order(settings, BatteryMode.SMART_MATCHING, Rule.R4_SOLAR_CYCLE, "peak hours: give back the stored sun"),
        mem,
    )


def apply_power_limit(
    snap: Snapshot,
    settings: Settings,
    mem: Memory,
    order: BatteryOrder,
    committed_load: float,
) -> tuple[BatteryOrder, Memory]:
    """R10 peak shaving, and the shift of the grid charge (arbiter).

    ``committed_load`` is the base load plus the water heater the decision
    keeps on: the battery charge comes after them, the radiators
    after the battery.
    """
    now = snap.now
    limit = settings.power_limit(now)

    if order.mode is BatteryMode.QUICK_CHARGE and committed_load + settings.charge_power > limit:
        order = _order(
            settings,
            BatteryMode.SMART_CHARGE_ONLY,
            Rule.POWER_LIMIT_SHIFT,
            f"grid charge paused: {committed_load:.0f} W already used of {limit:.0f} W",
            charge_start=order.charge_start,
        )

    if snap.grid_power is None:
        return order, mem
    without_battery = snap.grid_power - snap.battery.power
    shaving = mem.peak_shave_until is not None and now < mem.peak_shave_until
    if without_battery > limit:
        mem = replace(mem, peak_shave_until=now + timedelta(minutes=settings.peak_shave_hold_min))
        shaving = True
    if shaving and order.mode is not BatteryMode.SMART_MATCHING:
        order = _order(
            settings,
            BatteryMode.SMART_MATCHING,
            Rule.R10_PEAK_SHAVING,
            f"house above {limit:.0f} W: discharge to shave the peak",
        )
    return order, mem


# --- Entry point ----------------------------------------------------------------


def decide(snap: Snapshot, tariff: TariffProvider, settings: Settings, mem: Memory | None = None) -> Decision:
    mem = mem or Memory()
    now = snap.now
    snap, mem = read_meter(snap, settings, mem)
    slots = tariff.slots(now)
    slot = current_slot(slots, now)
    alerts: list[Alert] = list(tariff.warnings(now))
    if slot is None:
        raise ValueError(f"tariff has no slot for {now.isoformat()}")
    if snap.grid_power is None:
        alerts.append(Alert.INPUT_MISSING)

    peak = slot.peak
    expensive_now = is_expensive_peak(slot, slots, snap, settings)

    # 1-2. Surplus and its sharing (heating first).
    surplus = solar_surplus(snap, settings)
    left = surplus
    radiators_solar = min(max(0.0, snap.radiators_absorbable), left)
    left -= radiators_solar
    battery_share = min(battery_absorbable(snap, settings), left)
    left -= battery_share

    # 3. Water heater, then battery.
    tonight = next_offpeak_slot(slots, now)
    boiler_order, threshold, mem = decide_boiler(
        snap, settings, mem, slot, tonight.price if tonight else None, expensive_now, left
    )
    boiler_on = boiler_order.on if boiler_order.on is not None else bool(snap.boiler and snap.boiler.relay_on)
    boiler_on_solar = mem.boiler_solar_on

    if peak:
        battery_order, mem = decide_battery_peak(snap, settings, mem, slot, slots, expensive_now, boiler_on_solar)
    else:
        battery_order, mem = decide_battery_offpeak(snap, settings, mem, slot, slots)

    # 4. Power limit: base + water heater, then battery, then radiators.
    base = base_load(snap, settings)
    heater_heats = snap.boiler is None or snap.boiler.heating is not False
    boiler_draw = (snap.boiler.power if snap.boiler and snap.boiler.power else settings.boiler_power) if (
        boiler_on and heater_heats
    ) else 0.0
    committed = base + boiler_draw
    battery_order, mem = apply_power_limit(snap, settings, mem, battery_order, committed)
    battery_draw = settings.charge_power if battery_order.mode is BatteryMode.QUICK_CHARGE else 0.0
    limit = settings.power_limit(now)
    budget = max(0.0, limit - committed - battery_draw)

    # R7: the grid charge should have started by now.
    if (
        battery_order.mode is BatteryMode.QUICK_CHARGE
        and mem.charging_since is not None
        and _minutes(now - mem.charging_since) >= settings.charge_alert_delay_min
        and snap.battery.power < settings.charging_detect_w
        and snap.battery.soc < settings.charge_target_soc - 1
    ):
        alerts.append(Alert.CHARGE_NOT_STARTED)

    allocation = Allocation(
        surplus=round(surplus),
        base_load=round(base),
        radiators_solar=round(radiators_solar),
        battery=round(battery_share),
        boiler=round(left),
        boiler_threshold=None if threshold is None else round(threshold),
        radiators_budget=round(budget),
        power_limit=limit,
    )
    details = {
        "slot": slot.label,
        "price": slot.price,
        "price_certain": slot.certain,
        "expensive_now": expensive_now,
        "soc": snap.battery.soc,
        "grid_power": snap.grid_power,
    }
    return Decision(
        battery=battery_order,
        boiler=boiler_order,
        allocation=allocation,
        alerts=tuple(dict.fromkeys(alerts)),
        memory=mem,
        details=details,
    )
