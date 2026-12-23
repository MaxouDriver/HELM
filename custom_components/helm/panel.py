"""The "Helm" sidebar panel shipped with the integration.

One plain JavaScript file in ``frontend/``: no build step, versioned with the
integration. Home Assistant serves it, nothing has to be installed by hand.
"""

from __future__ import annotations

from pathlib import Path

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant, callback
from homeassistant.loader import async_get_integration

from .const import DOMAIN

PANEL_FILE = "helm-panel.js"
PANEL_URL = f"/{DOMAIN}_static/{PANEL_FILE}"
PANEL_PATH = DOMAIN
DATA_PANEL = f"{DOMAIN}_panel"


async def async_register_files(hass: HomeAssistant) -> None:
    """Once per start: a static path cannot be registered twice."""
    path = Path(__file__).parent / "frontend" / PANEL_FILE
    await hass.http.async_register_static_paths([StaticPathConfig(PANEL_URL, str(path), cache_headers=False)])


async def async_show_panel(hass: HomeAssistant) -> None:
    """Add the panel to the sidebar; a reload keeps the one already there."""
    if hass.data.get(DATA_PANEL):
        return
    hass.data[DATA_PANEL] = True
    integration = await async_get_integration(hass, DOMAIN)
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_PATH,
        webcomponent_name="helm-panel",
        sidebar_title="Helm",
        sidebar_icon="mdi:ship-wheel",
        # The version makes browsers fetch the new file after an update.
        module_url=f"{PANEL_URL}?v={integration.version}",
        require_admin=False,
    )


@callback
def async_hide_panel(hass: HomeAssistant) -> None:
    if hass.data.pop(DATA_PANEL, None):
        frontend.async_remove_panel(hass, PANEL_PATH)
