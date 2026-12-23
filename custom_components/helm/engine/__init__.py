"""Pure decision engine of Helm (no Home Assistant import, see ADR-001).

The Home Assistant integration around it only reads sensors into a
``Snapshot``, calls ``decide`` and applies (or, in advisory mode, logs) the
``Decision``.
"""

from .boiler import heating_from_jump, hot_water_liters, solar_threshold
from .decide import boiler_load_now, decide
from .model import (
    Alert,
    Allocation,
    BatteryInput,
    BatteryMode,
    BatteryOrder,
    BoilerInput,
    Decision,
    Memory,
    RelayOrder,
    Rule,
    Settings,
    Snapshot,
)
from .tariff import (
    TEMPO_PRICES_2026_08,
    PriceSlot,
    TariffProvider,
    TempoColor,
    TempoPrices,
    TempoTariff,
    parse_color,
    tempo_day,
)

__all__ = [
    "TEMPO_PRICES_2026_08",
    "Alert",
    "Allocation",
    "BatteryInput",
    "BatteryMode",
    "BatteryOrder",
    "BoilerInput",
    "Decision",
    "Memory",
    "PriceSlot",
    "RelayOrder",
    "Rule",
    "Settings",
    "Snapshot",
    "TariffProvider",
    "TempoColor",
    "TempoPrices",
    "TempoTariff",
    "boiler_load_now",
    "decide",
    "heating_from_jump",
    "hot_water_liters",
    "parse_color",
    "solar_threshold",
    "tempo_day",
]
