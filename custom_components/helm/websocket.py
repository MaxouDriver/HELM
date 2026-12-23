"""Websocket feed of the panel.

``helm/subscribe`` sends ``Controller.insights()`` at once, then after every
run (every minute, and at most every few seconds when a sensor changes).
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .const import DOMAIN
from .controller import Controller, signal_update


def _controller(hass: HomeAssistant) -> Controller | None:
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED:
            return entry.runtime_data
    return None


@callback
def async_register(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_subscribe)


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/subscribe"})
@callback
def ws_subscribe(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    controller = _controller(hass)
    if controller is None:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Helm is not loaded")
        return

    @callback
    def send() -> None:
        # Looked up each time: a reload replaces the controller.
        if (current := _controller(hass)) is not None:
            connection.send_message(websocket_api.event_message(msg["id"], current.insights()))

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(
        hass, signal_update(controller.entry.entry_id), send
    )
    connection.send_result(msg["id"])
    send()
