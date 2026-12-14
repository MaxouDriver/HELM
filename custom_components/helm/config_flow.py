"""UI configuration: which entities Helm reads and drives, then its settings."""

from __future__ import annotations

from dataclasses import fields
from datetime import date
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    BOOL_OPTIONS,
    CONF_BATTERY_CAPACITY,
    CONF_BATTERY_CHARGE_EFFICIENCY,
    CONF_BATTERY_CHARGE_LIMIT,
    CONF_BATTERY_EFFICIENCY,
    CONF_BATTERY_IN,
    CONF_BATTERY_MODE,
    CONF_BATTERY_OUT,
    CONF_BATTERY_SOC,
    CONF_BATTERY_SOC_MAX,
    CONF_BATTERY_SOC_MIN,
    CONF_BOILER_SWITCH,
    CONF_BOILER_TEMP_BOTTOM,
    CONF_BOILER_TEMP_TOP,
    CONF_BOILER_VOLUME,
    CONF_GRID_POWER,
    CONF_HOT_WATER_ALERT_L,
    CONF_NOTIFY,
    CONF_PRICES_VALID_FROM,
    CONF_RADIATORS_ABSORBABLE,
    CONF_RADIATORS_POWER,
    CONF_SOLAR_POWER,
    CONF_SOLAR_RADIATION,
    CONF_TEMPO_AFTER_TOMORROW_RED,
    CONF_TEMPO_TODAY,
    CONF_TEMPO_TOMORROW,
    CONF_VMC_MANUAL,
    CONF_VMC_SWITCH,
    CONF_VMC_TEMPERATURE,
    DEFAULT_INPUTS,
    DOMAIN,
    NUMBER_OPTIONS,
    PRICE_KEYS,
)
from .engine import TEMPO_PRICES_2026_08, Settings

REQUIRED = (
    CONF_TEMPO_TODAY,
    CONF_TEMPO_TOMORROW,
    CONF_GRID_POWER,
    CONF_BATTERY_SOC,
    CONF_BATTERY_MODE,
)

ENTITY_DOMAINS: dict[str, list[str]] = {
    CONF_TEMPO_TODAY: ["sensor", "select", "input_select"],
    CONF_TEMPO_TOMORROW: ["sensor", "select", "input_select"],
    CONF_TEMPO_AFTER_TOMORROW_RED: ["binary_sensor"],
    CONF_GRID_POWER: ["sensor"],
    CONF_SOLAR_POWER: ["sensor"],
    CONF_SOLAR_RADIATION: ["sensor"],
    CONF_BATTERY_SOC: ["sensor"],
    CONF_BATTERY_IN: ["sensor"],
    CONF_BATTERY_OUT: ["sensor"],
    CONF_BATTERY_CAPACITY: ["sensor"],
    CONF_BATTERY_EFFICIENCY: ["sensor"],
    CONF_BATTERY_CHARGE_EFFICIENCY: ["sensor"],
    CONF_BATTERY_MODE: ["select"],
    CONF_BATTERY_CHARGE_LIMIT: ["number"],
    CONF_BATTERY_SOC_MIN: ["number"],
    CONF_BATTERY_SOC_MAX: ["number"],
    CONF_BOILER_SWITCH: ["switch"],
    CONF_BOILER_TEMP_TOP: ["sensor"],
    CONF_BOILER_TEMP_BOTTOM: ["sensor"],
    CONF_VMC_SWITCH: ["switch"],
    CONF_VMC_TEMPERATURE: ["sensor"],
    CONF_VMC_MANUAL: ["input_boolean"],
    CONF_RADIATORS_POWER: ["sensor"],
    CONF_RADIATORS_ABSORBABLE: ["sensor"],
}


def _inputs_schema(current: dict[str, Any]) -> vol.Schema:
    schema: dict[Any, Any] = {}
    for key, domains in ENTITY_DOMAINS.items():
        value = current.get(key)
        sel = selector.EntitySelector(selector.EntitySelectorConfig(domain=domains))
        if key in REQUIRED:
            schema[vol.Required(key, default=value or vol.UNDEFINED)] = sel
        else:
            schema[vol.Optional(key, description={"suggested_value": value})] = sel
    schema[vol.Optional(CONF_NOTIFY, description={"suggested_value": current.get(CONF_NOTIFY)})] = str
    return vol.Schema(schema)


def _settings_schema(current: dict[str, Any]) -> vol.Schema:
    defaults = {f.name: f.default for f in fields(Settings)}
    schema: dict[Any, Any] = {}
    for key, (lo, hi, step, unit) in NUMBER_OPTIONS.items():
        schema[vol.Required(key, default=current.get(key, defaults[key]))] = selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=lo, max=hi, step=step, unit_of_measurement=unit, mode=selector.NumberSelectorMode.BOX
            )
        )
    for key in BOOL_OPTIONS:
        schema[vol.Required(key, default=current.get(key, defaults[key]))] = selector.BooleanSelector()
    schema[vol.Required(CONF_BOILER_VOLUME, default=current.get(CONF_BOILER_VOLUME, 50))] = selector.NumberSelector(
        selector.NumberSelectorConfig(min=10, max=500, step=5, unit_of_measurement="L")
    )
    schema[vol.Required(CONF_HOT_WATER_ALERT_L, default=current.get(CONF_HOT_WATER_ALERT_L, 50))] = (
        selector.NumberSelector(selector.NumberSelectorConfig(min=0, max=500, step=5, unit_of_measurement="L"))
    )
    valid_from = current.get(CONF_PRICES_VALID_FROM, TEMPO_PRICES_2026_08.valid_from.isoformat())
    schema[vol.Required(CONF_PRICES_VALID_FROM, default=valid_from)] = selector.DateSelector()
    for key in PRICE_KEYS:
        schema[vol.Required(key, default=current.get(key, getattr(TEMPO_PRICES_2026_08, key)))] = (
            selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0, max=2, step=0.0001, unit_of_measurement="€/kWh", mode=selector.NumberSelectorMode.BOX
                )
            )
        )
    return vol.Schema(schema)


class HelmConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        if user_input is not None:
            return self.async_create_entry(title="Helm", data=user_input)
        defaults = {k: v for k, v in DEFAULT_INPUTS.items() if self.hass.states.get(v) is not None}
        return self.async_show_form(step_id="user", data_schema=_inputs_schema(defaults))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return HelmOptionsFlow()


class HelmOptionsFlow(OptionsFlow):
    """Step 1: entities (stored in data). Step 2: settings (stored in options)."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self.hass.config_entries.async_update_entry(self.config_entry, data=user_input)
            return await self.async_step_settings()
        return self.async_show_form(step_id="init", data_schema=_inputs_schema(dict(self.config_entry.data)))

    async def async_step_settings(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            date.fromisoformat(user_input[CONF_PRICES_VALID_FROM])
            return self.async_create_entry(data=user_input)
        return self.async_show_form(step_id="settings", data_schema=_settings_schema(dict(self.config_entry.options)))
