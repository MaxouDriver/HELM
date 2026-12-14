"""Diagnostics download: snapshot, decision, memory and recent history."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.core import HomeAssistant

from . import HelmConfigEntry


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: HelmConfigEntry) -> dict[str, Any]:
    c = entry.runtime_data
    return {
        "config": dict(entry.data),
        "options": dict(entry.options),
        "settings": asdict(c.settings()),
        "advisory": c.advisory,
        "error": c.error,
        "decided_at": c.decided_at,
        "snapshot": asdict(c.snapshot) if c.snapshot else None,
        "decision": asdict(c.decision) if c.decision else None,
        "memory": c.memory_dict(),
        "history": list(c.history),
        "actions": list(c.actions),
    }
