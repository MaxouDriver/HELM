"""Set up Helm on a fake house: advisory mode logs, driving mode writes."""

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import async_mock_service

from custom_components.helm.const import DEFAULT_INPUTS, DOMAIN

HOUSE = {
    "sensor.jourtempo_couleur_aujourdhui": ("bleu", {"date": "2026-12-06"}),
    "sensor.jourtempo_couleur_demain": ("rouge", {"date": "2026-12-07"}),
    "sensor.grid_power_fast": ("500", {}),
    "sensor.zendure_solarflow_2400_ac_state_of_charge": ("20", {}),
    "sensor.zendure_solarflow_2400_ac_grid_input_power": ("0", {}),
    "sensor.zendure_solarflow_2400_ac_home_output_power": ("0", {}),
    "sensor.zendure_solarflow_2400_ac_usable_capacity": ("2.281", {}),
    "sensor.zendure_solarflow_2400_ac_round_trip_efficiency_ac": ("79.2", {}),
    "sensor.zendure_solarflow_2400_ac_measured_charge_efficiency": ("92.1", {}),
    "select.zendure_solarflow_2400_ac_operation_mode": ("smart_charge_only", {}),
    "number.zendure_solarflow_2400_ac_charge_power_limit": ("1000", {}),
    "number.zendure_solarflow_2400_ac_lower_soc_limit": ("10", {}),
    "number.zendure_solarflow_2400_ac_upper_soc_limit": ("90", {}),
    "switch.shellyplus1_d8132ad2cc5c": ("off", {}),
    "switch.sonoff_100242908f_1": ("off", {}),
    "sensor.lanyard_mini_hygrometer_2150_temperature": ("18.3", {}),
    "input_boolean.vmc_heater_manual_mode": ("off", {}),
    "sensor.radiator_orchestrator_radiators_budget": ("3500", {"radiators_power_w": 0}),
}


async def _setup(hass: HomeAssistant, freezer):
    await hass.config.async_set_time_zone("Europe/Paris")
    freezer.move_to("2026-12-07T03:00:00+01:00")  # eve of a red day, charge time
    for entity_id, (state, attrs) in HOUSE.items():
        hass.states.async_set(entity_id, state, attrs)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.FORM
    data = {k: v for k, v in DEFAULT_INPUTS.items() if v in HOUSE}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], data)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    await entry.runtime_data.async_run()
    await hass.async_block_till_done()
    return entry


async def test_advisory_mode_decides_without_writing(hass: HomeAssistant, freezer) -> None:
    select_calls = async_mock_service(hass, "select", "select_option")
    await _setup(hass, freezer)
    mode = hass.states.get("sensor.helm_battery_mode")
    assert mode.state == "quick_charge"
    assert mode.attributes["rule"] == "R1"
    assert hass.states.get("sensor.helm_water_heater").state == "on"  # night heating
    assert hass.states.get("switch.helm_advisory_mode").state == "on"
    assert select_calls == []


async def test_driving_mode_applies_the_orders(hass: HomeAssistant, freezer) -> None:
    select_calls = async_mock_service(hass, "select", "select_option")
    await _setup(hass, freezer)
    # The switch platform is loaded by the setup: mock its service afterwards.
    switch_calls = async_mock_service(hass, "switch", "turn_on")
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.helm_advisory_mode"}, blocking=True
    )
    await hass.async_block_till_done()
    assert [c.data["option"] for c in select_calls] == ["quick_charge"]
    assert [c.data["entity_id"] for c in switch_calls] == ["switch.shellyplus1_d8132ad2cc5c"]
