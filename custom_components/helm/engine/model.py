"""Inputs, settings, memory and outputs of the decision engine.

Everything here is plain data: no Home Assistant import, no I/O. The adapter
fills a ``Snapshot`` from sensors, the engine returns a ``Decision`` and a new
``Memory`` that the adapter hands back on the next call.

Sign conventions (all powers in W, AC side):
- ``grid_power``: positive = import from the grid, negative = export.
- ``battery_power``: positive = the battery charges, negative = it discharges.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum


class BatteryMode(StrEnum):
    """Operation modes of the Zendure SolarFlow (select ``operation_mode``)."""

    QUICK_CHARGE = "quick_charge"
    SMART_MATCHING = "smart_matching"
    SMART_CHARGE_ONLY = "smart_charge_only"


class Rule(StrEnum):
    """The rule of ADR-001 that produced a battery order."""

    R1_GRID_CHARGE = "R1"
    R2_EXPENSIVE_PEAK = "R2"
    R3_NIGHT_HOLD = "R3"
    R4_SOLAR_CYCLE = "R4"
    R5_KEEP_FOR_EXPENSIVE = "R5"
    R9_WAIT_FOR_START = "R9"
    R10_PEAK_SHAVING = "R10"
    R10_LOW_DEMAND = "R10_low_demand"
    BOILER_ON_SOLAR = "boiler_solar"
    POWER_LIMIT_SHIFT = "power_limit_shift"


class Alert(StrEnum):
    CHARGE_NOT_STARTED = "charge_not_started"  # R7
    PRICE_GRID_STALE = "price_grid_stale"  # R8
    TEMPO_COLOR_UNKNOWN = "tempo_color_unknown"
    INPUT_MISSING = "input_missing"


@dataclass(frozen=True)
class Settings:
    """Tunable values. Defaults are the ones chosen in ADR-001."""

    # Economics (€/kWh)
    wear_cost: float = 0.02
    min_margin: float = 0.05
    boiler_margin: float = 0.03
    # Battery
    charge_target_soc: float = 90.0
    soc_min: float = 10.0
    soc_max: float = 90.0
    # R2: 5-100 % on expensive days, only once validated (open question).
    expensive_wide_range: bool = False
    expensive_soc_min: float = 5.0
    expensive_soc_max: float = 100.0
    charge_power: float = 1000.0  # W drawn from the grid by quick_charge
    max_discharge_power: float = 800.0
    charge_finish_margin_h: float = 1.0  # R9: finish this long before the peak
    charge_alert_delay_min: float = 15.0  # R7
    charging_detect_w: float = 50.0  # battery_power above this = charging
    # Power limits (W): day 06-22, night 22-06
    day_power_limit: float = 5200.0
    night_power_limit: float = 6000.0
    peak_shave_hold_min: float = 5.0
    # R10: discharge only when the house would import more than this
    # (0 disables). Losses are ~33 W fixed + 2.6 %: high power discharge pays.
    priority_discharge_w: float = 400.0
    priority_discharge_hysteresis_w: float = 150.0
    # The demand must stay across the threshold this long before the mode
    # changes: every change is a write to the Zendure.
    priority_discharge_confirm_min: float = 5.0
    # Boiler (water heater on a relay)
    boiler_power: float = 1200.0
    boiler_night_start: float = 22.25  # 22:15
    boiler_night_end: float = 4.5  # 04:30
    boiler_on_delay_min: float = 5.0
    boiler_off_import_w: float = 100.0
    boiler_off_delay_min: float = 2.5
    boiler_min_off_min: float = 10.0
    radiation_max_variation: float = 0.25  # relative, over the on-delay window
    # VMC heater (600 W on/off, same rank as the radiators)
    vmc_power: float = 600.0
    vmc_on_below: float = 21.0
    vmc_off_above: float = 21.5
    vmc_on_delay_min: float = 5.0
    vmc_off_import_w: float = 300.0
    vmc_off_delay_min: float = 5.0
    vmc_min_off_min: float = 5.0
    # Peak / off-peak hours of the tariff (local wall clock)
    peak_start_hour: int = 6
    peak_end_hour: int = 22

    def power_limit(self, now: datetime) -> float:
        is_day = self.peak_start_hour <= now.hour < self.peak_end_hour
        return self.day_power_limit if is_day else self.night_power_limit


@dataclass(frozen=True)
class BatteryInput:
    soc: float  # %
    power: float = 0.0  # W, + charging / - discharging
    usable_capacity_kwh: float = 2.28  # between soc_min and soc_max
    round_trip_efficiency: float = 0.792
    charge_efficiency: float = 0.921
    mode: BatteryMode | None = None  # current mode, for logs only


@dataclass(frozen=True)
class BoilerInput:
    relay_on: bool
    # True: the element draws power; False: the thermostat cut (tank full);
    # None: unknown. The adapter or ``BoilerPowerEstimator`` fills it.
    heating: bool | None = None
    power: float | None = None  # measured W, else settings.boiler_power
    temp_top: float | None = None
    temp_bottom: float | None = None


@dataclass(frozen=True)
class VmcInput:
    relay_on: bool
    temperature: float | None = None  # room the heater warms
    manual: bool = False  # user forced it: Helm leaves the relay alone


@dataclass(frozen=True)
class Snapshot:
    now: datetime  # timezone-aware, local
    battery: BatteryInput
    grid_power: float | None
    solar_power: float | None = None
    boiler: BoilerInput | None = None
    vmc: VmcInput | None = None
    radiators_power: float = 0.0  # W drawn now by the radiators
    radiators_absorbable: float = 0.0  # W Orchestrator could take from the sun now
    solar_radiation: float | None = None  # W/m², to check the sky is steady


@dataclass(frozen=True)
class Memory:
    """What the engine must remember between two calls (timers, latches)."""

    # Grid charge of the night (R1/R9), keyed by the start of the peak it serves.
    charge_done_for: datetime | None = None
    charging_for: datetime | None = None
    charging_since: datetime | None = None
    peak_shave_until: datetime | None = None
    priority_discharge_active: bool = True
    priority_discharge_pending_since: datetime | None = None
    # Boiler on solar
    boiler_solar_on: bool = False
    boiler_surplus_since: datetime | None = None
    boiler_radiation_min: float | None = None
    boiler_radiation_max: float | None = None
    boiler_import_since: datetime | None = None
    boiler_off_since: datetime | None = None
    boiler_full_until: datetime | None = None
    boiler_last_heat: str | None = None  # "night" or "solar"
    # VMC heater
    vmc_solar_on: bool = False
    vmc_surplus_since: datetime | None = None
    vmc_import_since: datetime | None = None
    vmc_off_since: datetime | None = None


@dataclass(frozen=True)
class BatteryOrder:
    mode: BatteryMode
    rule: Rule
    reason: str
    soc_min: float
    soc_max: float
    charge_power: float | None = None
    charge_start: datetime | None = None  # R9, when a grid charge is planned


@dataclass(frozen=True)
class RelayOrder:
    on: bool | None  # None = leave as is
    reason: str


@dataclass(frozen=True)
class Allocation:
    """How the solar surplus and the power budget are shared (one arbiter)."""

    surplus: float  # W of sun left after the uncontrollable loads
    base_load: float
    vmc: float
    radiators_solar: float  # published for Radiator Orchestrator
    battery: float
    boiler: float  # surplus left for the boiler (before its threshold)
    boiler_threshold: float | None  # None = boiler forbidden on solar now
    radiators_budget: float  # published for Radiator Orchestrator
    power_limit: float


@dataclass(frozen=True)
class Decision:
    battery: BatteryOrder
    boiler: RelayOrder
    vmc: RelayOrder
    allocation: Allocation
    alerts: tuple[Alert, ...]
    memory: Memory
    details: dict = field(default_factory=dict)
