"""Water heater on a relay: night heating, solar runs, hot water indicators.

A relay can only switch the full power P on or off, and the grid supplies
whatever the sun does not cover, at the peak price. Turn the heater on only if

    S >= P * (p_HP - p_HC + m) / p_HP

with S the surplus the battery cannot take, p_HC the price of tonight's
heating it replaces and m a safety margin (0.03 €/kWh). With Tempo prices and
1200 W this gives about 450 W on blue and white days. On an expensive peak
(red day) the heater never runs on the sun.

Then: switch on after 5 min of steady surplus and steady sky, switch off after
2-3 min of import, wait 10 min before switching on again.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta

from .model import Memory, RelayOrder, Settings, Snapshot
from .tariff import PriceSlot


def _hours(moment: datetime) -> float:
    return moment.hour + moment.minute / 60


def in_night_window(moment: datetime, settings: Settings) -> bool:
    h = _hours(moment)
    start, end = settings.boiler_night_start, settings.boiler_night_end
    return h >= start or h < end if start > end else start <= h < end


def next_night_start(moment: datetime, settings: Settings) -> datetime:
    hour = int(settings.boiler_night_start)
    minute = round((settings.boiler_night_start - hour) * 60)
    candidate = moment.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return candidate if candidate > moment else candidate + timedelta(days=1)


def solar_threshold(power: float, peak_price: float, offpeak_price: float, margin: float) -> float:
    return power * (peak_price - offpeak_price + margin) / peak_price


def _off(mem: Memory, now: datetime, reason: str) -> tuple[RelayOrder, Memory]:
    was_on = mem.boiler_solar_on
    mem = replace(
        mem,
        boiler_solar_on=False,
        boiler_import_since=None,
        boiler_surplus_since=None,
        boiler_radiation_min=None,
        boiler_radiation_max=None,
        boiler_off_since=now if was_on else mem.boiler_off_since,
    )
    return RelayOrder(False, reason), mem


def decide_boiler(
    snap: Snapshot,
    settings: Settings,
    mem: Memory,
    slot: PriceSlot,
    offpeak_price: float | None,
    expensive_now: bool,
    surplus_left: float,
) -> tuple[RelayOrder, float | None, Memory]:
    """Return the relay order, the solar threshold (None = forbidden) and memory."""
    boiler = snap.boiler
    now = snap.now
    if boiler is None:
        return RelayOrder(None, "not configured"), None, mem

    if in_night_window(now, settings):
        if boiler.relay_on and boiler.heating:
            mem = replace(mem, boiler_last_heat="night")
        mem = replace(mem, boiler_solar_on=False, boiler_surplus_since=None, boiler_import_since=None)
        return RelayOrder(True, "night heating (off-peak)"), None, mem

    if not slot.peak:
        order, mem = _off(mem, now, "off-peak, outside the night heating window")
        return order, None, mem

    power = boiler.power or settings.boiler_power
    if expensive_now or offpeak_price is None:
        order, mem = _off(mem, now, "expensive peak: no solar run")
        return order, None, mem
    threshold = solar_threshold(power, slot.price, offpeak_price, settings.boiler_margin)

    if mem.boiler_solar_on:
        if boiler.relay_on and boiler.heating is False:
            order, mem = _off(mem, now, "tank full (thermostat cut)")
            return order, threshold, replace(mem, boiler_full_until=next_night_start(now, settings))
        if boiler.relay_on and boiler.heating:
            mem = replace(mem, boiler_last_heat="solar")
        grid = snap.grid_power
        if grid is not None and grid > settings.boiler_off_import_w:
            since = mem.boiler_import_since or now
            if (now - since).total_seconds() / 60 >= settings.boiler_off_delay_min:
                order, mem = _off(mem, now, f"importing {grid:.0f} W: surplus gone")
                return order, threshold, mem
            return RelayOrder(True, "importing, waiting before cut"), threshold, replace(mem, boiler_import_since=since)
        return RelayOrder(True, "solar surplus"), threshold, replace(mem, boiler_import_since=None)

    if mem.boiler_full_until is not None and now < mem.boiler_full_until:
        return RelayOrder(False, "tank full until tonight"), threshold, mem
    resting = mem.boiler_off_since is not None and now - mem.boiler_off_since < timedelta(
        minutes=settings.boiler_min_off_min
    )
    if resting:
        return RelayOrder(False, "rest after switch-off (relay wear)"), threshold, mem
    if surplus_left < threshold:
        order, mem = _off(mem, now, f"surplus {surplus_left:.0f} W below {threshold:.0f} W")
        return order, threshold, mem

    since = mem.boiler_surplus_since or now
    rad = snap.solar_radiation
    lo = mem.boiler_radiation_min if mem.boiler_surplus_since else None
    hi = mem.boiler_radiation_max if mem.boiler_surplus_since else None
    if rad is not None:
        lo = rad if lo is None else min(lo, rad)
        hi = rad if hi is None else max(hi, rad)
    mem = replace(mem, boiler_surplus_since=since, boiler_radiation_min=lo, boiler_radiation_max=hi)
    if (now - since).total_seconds() / 60 < settings.boiler_on_delay_min:
        return RelayOrder(False, "surplus, waiting for it to last"), threshold, mem
    if lo is not None and hi is not None and hi > 0 and (hi - lo) / hi > settings.radiation_max_variation:
        # Passing clouds: restart the steady window from now.
        mem = replace(mem, boiler_surplus_since=now, boiler_radiation_min=rad, boiler_radiation_max=rad)
        return RelayOrder(False, "sky not steady"), threshold, mem
    mem = replace(
        mem,
        boiler_solar_on=True,
        boiler_surplus_since=None,
        boiler_radiation_min=None,
        boiler_radiation_max=None,
        boiler_import_since=None,
    )
    return RelayOrder(True, f"solar surplus {surplus_left:.0f} W ≥ {threshold:.0f} W"), threshold, mem


# --- Measures and indicators ------------------------------------------------------


def heating_from_jump(grid_before: float, grid_after: float, expected_power: float) -> tuple[bool, float]:
    """Did the element start when the relay closed? Returns (heating, measured W).

    No clamp is free on the energy meter: the power of the water heater is the
    jump of the grid power when its contactor switches. No jump: the
    thermostat had already cut, the tank is full.
    """
    jump = grid_after - grid_before
    return jump >= 0.5 * expected_power, max(0.0, jump)


def hot_water_liters(
    volume: float, temp_top: float | None, temp_bottom: float | None, cold: float = 15.0, use: float = 40.0
) -> float | None:
    """Litres of water at ``use`` °C the tank can give (mixed with cold water)."""
    temps = [t for t in (temp_top, temp_bottom) if t is not None]
    if not temps:
        return None
    mean = sum(temps) / len(temps)
    if mean <= cold:
        return 0.0
    return max(0.0, volume * (mean - cold) / (use - cold))
