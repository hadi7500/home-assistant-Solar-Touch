"""Redacted diagnostics for Solar Touch."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import (
    CONF_SCAN_INTERVAL,
    DEFAULT_DIRECT_SCAN_INTERVAL,
    SOURCE_DIRECT,
)
from .health import diagnostic_summary


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Describe collection health without exporting credentials or telemetry."""
    coordinator = entry.runtime_data
    payload = coordinator.data or {}
    return diagnostic_summary(
        source=SOURCE_DIRECT,
        interval_seconds=int(entry.options.get(
            CONF_SCAN_INTERVAL, entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_DIRECT_SCAN_INTERVAL)
        )),
        update_success=coordinator.last_update_success,
        health=coordinator.health,
        field_count=len(payload.get("sensors", {})),
        source_available=payload.get("available"),
    )
