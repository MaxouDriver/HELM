"""Helm: one arbiter for the battery, and the water heater (ADR-001)."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN, PLATFORMS
from .controller import Controller, journal_store
from .panel import async_hide_panel, async_register_files, async_show_panel
from .websocket import async_register as async_register_websocket

type HelmConfigEntry = ConfigEntry[Controller]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    await async_register_files(hass)
    async_register_websocket(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: HelmConfigEntry) -> bool:
    controller = Controller(hass, entry)
    entry.runtime_data = controller
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await controller.async_start()
    await async_show_panel(hass)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: HelmConfigEntry) -> bool:
    await entry.runtime_data.async_stop()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: HelmConfigEntry) -> None:
    async_hide_panel(hass)
    await journal_store(hass, entry.entry_id).async_remove()


async def _async_reload(hass: HomeAssistant, entry: HelmConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
