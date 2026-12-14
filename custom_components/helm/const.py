"""Constants of the Helm integration."""

from __future__ import annotations

import logging

from homeassistant.const import Platform

DOMAIN = "helm"
LOGGER = logging.getLogger(__package__)
PLATFORMS = [Platform.SENSOR, Platform.SWITCH]

TICK_SECONDS = 60  # the engine runs every minute and on every input change
DEBOUNCE_SECONDS = 5
JUMP_DELAY_SECONDS = 20  # wait for the meter after the water-heater contactor closes
HISTORY_SIZE = 50
EVENT_DECISION = f"{DOMAIN}_decision"

# --- Inputs (config entry data) -------------------------------------------------
CONF_TEMPO_TODAY = "tempo_today"
CONF_TEMPO_TOMORROW = "tempo_tomorrow"
CONF_TEMPO_AFTER_TOMORROW_RED = "tempo_after_tomorrow_red"
CONF_GRID_POWER = "grid_power"
CONF_SOLAR_POWER = "solar_power"
CONF_SOLAR_RADIATION = "solar_radiation"
CONF_BATTERY_SOC = "battery_soc"
CONF_BATTERY_IN = "battery_input_power"
CONF_BATTERY_OUT = "battery_output_power"
CONF_BATTERY_CAPACITY = "battery_usable_capacity"
CONF_BATTERY_EFFICIENCY = "battery_round_trip_efficiency"
CONF_BATTERY_CHARGE_EFFICIENCY = "battery_charge_efficiency"
CONF_BATTERY_MODE = "battery_mode_select"
CONF_BATTERY_CHARGE_LIMIT = "battery_charge_power_number"
CONF_BATTERY_SOC_MIN = "battery_soc_min_number"
CONF_BATTERY_SOC_MAX = "battery_soc_max_number"
CONF_BOILER_SWITCH = "boiler_switch"
CONF_BOILER_TEMP_TOP = "boiler_temp_top"
CONF_BOILER_TEMP_BOTTOM = "boiler_temp_bottom"
CONF_VMC_SWITCH = "vmc_switch"
CONF_VMC_TEMPERATURE = "vmc_temperature"
CONF_VMC_MANUAL = "vmc_manual"
CONF_RADIATORS_POWER = "radiators_power"
CONF_RADIATORS_ABSORBABLE = "radiators_absorbable"
CONF_NOTIFY = "notify_service"

# Defaults: the entities of the installation described in ADR-001.
DEFAULT_INPUTS: dict[str, str] = {
    CONF_TEMPO_TODAY: "sensor.jourtempo_couleur_aujourdhui",
    CONF_TEMPO_TOMORROW: "sensor.jourtempo_couleur_demain",
    CONF_TEMPO_AFTER_TOMORROW_RED: "binary_sensor.jourtempo_apres_demain_rouge",
    CONF_GRID_POWER: "sensor.grid_power_fast",
    CONF_SOLAR_POWER: "sensor.production_solaire",
    CONF_SOLAR_RADIATION: "sensor.gw1200a_solar_radiation",
    CONF_BATTERY_SOC: "sensor.zendure_solarflow_2400_ac_state_of_charge",
    CONF_BATTERY_IN: "sensor.zendure_solarflow_2400_ac_grid_input_power",
    CONF_BATTERY_OUT: "sensor.zendure_solarflow_2400_ac_home_output_power",
    CONF_BATTERY_CAPACITY: "sensor.zendure_solarflow_2400_ac_usable_capacity",
    CONF_BATTERY_EFFICIENCY: "sensor.zendure_solarflow_2400_ac_round_trip_efficiency_ac",
    CONF_BATTERY_CHARGE_EFFICIENCY: "sensor.zendure_solarflow_2400_ac_measured_charge_efficiency",
    CONF_BATTERY_MODE: "select.zendure_solarflow_2400_ac_operation_mode",
    CONF_BATTERY_CHARGE_LIMIT: "number.zendure_solarflow_2400_ac_charge_power_limit",
    CONF_BATTERY_SOC_MIN: "number.zendure_solarflow_2400_ac_lower_soc_limit",
    CONF_BATTERY_SOC_MAX: "number.zendure_solarflow_2400_ac_upper_soc_limit",
    CONF_BOILER_SWITCH: "switch.shellyplus1_d8132ad2cc5c",
    CONF_VMC_SWITCH: "switch.sonoff_100242908f_1",
    CONF_VMC_TEMPERATURE: "sensor.lanyard_mini_hygrometer_2150_temperature",
    CONF_VMC_MANUAL: "input_boolean.vmc_heater_manual_mode",
    CONF_RADIATORS_POWER: "sensor.radiator_orchestrator_radiators_budget",
}

# Radiator Orchestrator publishes the radiators' draw as an attribute of its budget sensor.
RADIATORS_POWER_ATTRIBUTE = "radiators_power_w"

# --- Settings (options) -----------------------------------------------------------
# Option key -> (Settings field, min, max, step, unit). Price grid keys below.
NUMBER_OPTIONS: dict[str, tuple[float, float, float, str]] = {
    "wear_cost": (0.0, 0.2, 0.005, "€/kWh"),
    "min_margin": (0.0, 0.3, 0.005, "€/kWh"),
    "boiler_margin": (0.0, 0.2, 0.005, "€/kWh"),
    "charge_target_soc": (50, 100, 1, "%"),
    "soc_min": (0, 50, 1, "%"),
    "soc_max": (50, 100, 1, "%"),
    "charge_power": (100, 2400, 50, "W"),
    "day_power_limit": (1000, 12000, 100, "W"),
    "night_power_limit": (1000, 12000, 100, "W"),
    "priority_discharge_w": (0, 1500, 50, "W"),
    "boiler_power": (500, 3000, 50, "W"),
    "vmc_power": (100, 2000, 50, "W"),
    "vmc_on_below": (15, 25, 0.5, "°C"),
    "vmc_off_above": (15, 26, 0.5, "°C"),
}
BOOL_OPTIONS = ("expensive_wide_range",)
CONF_BOILER_VOLUME = "boiler_volume"
CONF_HOT_WATER_ALERT_L = "hot_water_alert_liters"
CONF_PRICES_VALID_FROM = "prices_valid_from"
PRICE_KEYS = ("blue_hc", "blue_hp", "white_hc", "white_hp", "red_hc", "red_hp")
