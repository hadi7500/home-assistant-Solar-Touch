"""Read a SolarMax PV9000 inverter directly from Home Assistant."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import logging
import time

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    CONF_ALLOW_SETTINGS, CONF_HOST, CONF_PORT, CONF_UNIT_ID, CONF_SCAN_INTERVAL,
    DEFAULT_DIRECT_UNIT_ID, DEFAULT_DIRECT_SCAN_INTERVAL, DOMAIN,
)
from .direct_profile.ha import seconds_until_safe_window, snapshot_payload
from .direct_profile.profile import read_profile_snapshot
from .direct_profile.settings import SettingError, read_settings, write_setting
from .health import TelemetryHealth

_LOGGER = logging.getLogger(__name__)


class DirectSolarMaxCoordinator(DataUpdateCoordinator[dict]):
    """Own the one serialized Modbus connection for a config entry."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.host = str(entry.options.get(CONF_HOST, entry.data[CONF_HOST]))
        self.port = int(entry.options.get(CONF_PORT, entry.data[CONF_PORT]))
        self.unit_id = int(entry.options.get(
            CONF_UNIT_ID, entry.data.get(CONF_UNIT_ID, DEFAULT_DIRECT_UNIT_ID)
        ))
        interval = int(entry.options.get(
            CONF_SCAN_INTERVAL, entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_DIRECT_SCAN_INTERVAL)
        ))
        self.allow_settings = bool(entry.options.get(CONF_ALLOW_SETTINGS))
        self._metadata_cache: dict = {}
        self._capture_lock = asyncio.Lock()
        self.health = TelemetryHealth()
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_direct",
            update_interval=timedelta(seconds=max(10, interval)),
        )

    async def _async_update_data(self) -> dict:
        async with self._capture_lock:
            await self._wait_for_safe_window()
            try:
                snapshot = await self.hass.async_add_executor_job(
                    read_profile_snapshot,
                    self.host,
                    self.unit_id,
                    4,
                    1.0,
                    self._metadata_cache,
                    300.0,
                    self.port,
                )
                payload = snapshot_payload(snapshot)
                self.health.observe(payload["sensors"])
                if self.allow_settings:
                    await asyncio.sleep(1)
                    payload["settings"] = await self.hass.async_add_executor_job(
                        read_settings, self.host, self.port, self.unit_id
                    )
                return payload
            except (OSError, ValueError, RuntimeError) as exc:
                raise UpdateFailed(f"SolarMax direct read failed: {exc}") from exc

    async def _wait_for_safe_window(self) -> None:
        delay = seconds_until_safe_window(time.time())
        if delay:
            _LOGGER.debug("Waiting %.0f seconds for the cloud quiet window", delay)
            await asyncio.sleep(delay)

    async def async_write_setting(self, key: str, raw: int) -> None:
        """Change one setting in the same queue as the readings, then show what the inverter holds."""
        if not self.allow_settings:
            raise HomeAssistantError("Changing inverter settings is turned off")
        async with self._capture_lock:
            await self._wait_for_safe_window()
            try:
                settings = await self.hass.async_add_executor_job(
                    write_setting, self.host, self.port, self.unit_id, key, raw
                )
            except (OSError, ValueError, SettingError) as exc:
                raise HomeAssistantError(str(exc)) from exc
        self.async_set_updated_data({**self.data, "settings": settings})
