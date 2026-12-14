"""Advisory mode: on (default) = compute and log, never touch a device."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import STATE_OFF
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import HelmConfigEntry
from .entity import HelmEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: HelmConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([AdvisorySwitch(entry.runtime_data)])


class AdvisorySwitch(HelmEntity, SwitchEntity, RestoreEntity):
    _attr_icon = "mdi:account-tie-voice"

    def __init__(self, controller) -> None:
        super().__init__(controller, "advisory_mode")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        # Only an explicit "off" leaves advisory mode: a new install never drives.
        self.controller.advisory = not (last is not None and last.state == STATE_OFF)

    @property
    def is_on(self) -> bool:
        return self.controller.advisory

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.controller.async_set_advisory(True)
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.controller.async_set_advisory(False)
        self.async_write_ha_state()
