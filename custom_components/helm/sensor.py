"""Sensors: what Helm wants, why, and what it publishes for Radiator Orchestrator."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, UnitOfPower, UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import HelmConfigEntry
from .const import CONF_BOILER_TEMP_BOTTOM, CONF_BOILER_TEMP_TOP
from .controller import Controller
from .engine import BatteryMode, Rule
from .entity import HelmEntity


def _relay(on: bool | None) -> str:
    return "unchanged" if on is None else ("on" if on else "off")


@dataclass(frozen=True, kw_only=True)
class HelmSensorDescription(SensorEntityDescription):
    value: Callable[[Controller], Any]
    attrs: Callable[[Controller], dict[str, Any]] | None = None


def _battery_attrs(c: Controller) -> dict[str, Any]:
    o = c.decision.battery
    return {
        "rule": o.rule.value,
        "reason": o.reason,
        "soc_min": o.soc_min,
        "soc_max": o.soc_max,
        "charge_power": o.charge_power,
        "charge_start": o.charge_start.isoformat() if o.charge_start else None,
        "current_mode": c.snapshot.battery.mode.value if c.snapshot and c.snapshot.battery.mode else None,
    }


def _allocation_attrs(c: Controller) -> dict[str, Any]:
    a = c.decision.allocation
    return {
        "base_load": a.base_load,
        "vmc_heater": a.vmc,
        "radiators": a.radiators_solar,
        "battery": a.battery,
        "water_heater": a.boiler,
        "water_heater_threshold": a.boiler_threshold,
        "power_limit": a.power_limit,
    }


SENSORS: tuple[HelmSensorDescription, ...] = (
    HelmSensorDescription(
        key="battery_mode",
        device_class=SensorDeviceClass.ENUM,
        options=[m.value for m in BatteryMode],
        icon="mdi:home-battery",
        value=lambda c: c.decision.battery.mode.value,
        attrs=_battery_attrs,
    ),
    HelmSensorDescription(
        key="battery_rule",
        device_class=SensorDeviceClass.ENUM,
        options=[r.value for r in Rule],
        icon="mdi:scale-balance",
        value=lambda c: c.decision.battery.rule.value,
        attrs=lambda c: {"reason": c.decision.battery.reason},
    ),
    HelmSensorDescription(
        key="charge_start",
        device_class=SensorDeviceClass.TIMESTAMP,
        icon="mdi:battery-clock",
        value=lambda c: c.decision.battery.charge_start,
    ),
    HelmSensorDescription(
        key="water_heater",
        device_class=SensorDeviceClass.ENUM,
        options=["on", "off", "unchanged"],
        icon="mdi:water-boiler",
        value=lambda c: _relay(c.decision.boiler.on),
        attrs=lambda c: {
            "reason": c.decision.boiler.reason,
            "threshold": c.decision.allocation.boiler_threshold,
            "last_heat": c.memory.boiler_last_heat,
        },
    ),
    HelmSensorDescription(
        key="vmc_heater",
        device_class=SensorDeviceClass.ENUM,
        options=["on", "off", "unchanged"],
        icon="mdi:radiator",
        value=lambda c: _relay(c.decision.vmc.on),
        attrs=lambda c: {"reason": c.decision.vmc.reason},
    ),
    HelmSensorDescription(
        key="radiators_solar",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:solar-power-variant",
        value=lambda c: c.decision.allocation.radiators_solar,
    ),
    HelmSensorDescription(
        key="radiators_budget",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:gauge",
        value=lambda c: c.decision.allocation.radiators_budget,
    ),
    HelmSensorDescription(
        key="solar_surplus",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:solar-power",
        value=lambda c: c.decision.allocation.surplus,
        attrs=_allocation_attrs,
    ),
    HelmSensorDescription(
        key="alerts",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:alert-outline",
        value=lambda c: len(c.decision.alerts),
        attrs=lambda c: {"alerts": [a.value for a in c.decision.alerts]},
    ),
    HelmSensorDescription(
        key="last_decision",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        icon="mdi:history",
        value=lambda c: c.decided_at,
        attrs=lambda c: {
            "advisory": c.advisory,
            "error": c.error,
            "details": c.decision.details,
            "history": list(c.history)[:20],
            "actions": list(c.actions)[:10],
        },
    ),
)

HOT_WATER = HelmSensorDescription(
    key="hot_water",
    device_class=SensorDeviceClass.VOLUME_STORAGE,
    native_unit_of_measurement=UnitOfVolume.LITERS,
    state_class=SensorStateClass.MEASUREMENT,
    icon="mdi:shower-head",
    value=lambda c: None if c.hot_water is None else round(c.hot_water),
    attrs=lambda c: {"low": c.hot_water_alert, "last_heat": c.memory.boiler_last_heat},
)


async def async_setup_entry(
    hass: HomeAssistant, entry: HelmConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    c = entry.runtime_data
    descriptions = list(SENSORS)
    if c.cfg.get(CONF_BOILER_TEMP_TOP) or c.cfg.get(CONF_BOILER_TEMP_BOTTOM):
        descriptions.append(HOT_WATER)
    async_add_entities(HelmSensor(c, d) for d in descriptions)


class HelmSensor(HelmEntity, SensorEntity):
    entity_description: HelmSensorDescription

    def __init__(self, controller: Controller, description: HelmSensorDescription) -> None:
        super().__init__(controller, description.key)
        self.entity_description = description

    @property
    def available(self) -> bool:
        return self.controller.decision is not None

    @property
    def native_value(self) -> Any:
        if self.controller.decision is None:
            return None
        return self.entity_description.value(self.controller)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.controller.decision is None or self.entity_description.attrs is None:
            return None
        return self.entity_description.attrs(self.controller)
