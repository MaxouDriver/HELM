"""Helm: one arbiter for the battery, the water heater and the VMC heater (ADR-001)."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import PLATFORMS
from .controller import Controller

type HelmConfigEntry = ConfigEntry[Controller]


async def async_setup_entry(hass: HomeAssistant, entry: HelmConfigEntry) -> bool:
    controller = Controller(hass, entry)
    entry.runtime_data = controller
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await controller.async_start()
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: HelmConfigEntry) -> bool:
    await entry.runtime_data.async_stop()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_reload(hass: HomeAssistant, entry: HelmConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
