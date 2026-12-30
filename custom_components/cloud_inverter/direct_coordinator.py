"""Read a SolarMax PV9000 inverter directly from Home Assistant."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import logging
import time

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    CONF_ALLOW_SETTINGS, CONF_HOST, CONF_PORT, CONF_UNIT_ID, CONF_SCAN_INTERVAL, CONF_UPLOAD_PAUSE,
    DEFAULT_UPLOAD_PAUSE, DEFAULT_DIRECT_UNIT_ID, DEFAULT_DIRECT_SCAN_INTERVAL, DOMAIN,
)
from .direct_profile.ha import CHANGE_BUDGET_SECONDS, seconds_until_safe_window, snapshot_payload
from .direct_profile.profile import read_profile_snapshot
from .direct_profile.settings import check_change, read_settings, write_setting
from .health import TelemetryHealth

_LOGGER = logging.getLogger(__name__)
SETTLE_SECONDS = 3
KEEP_SECONDS = 180  # A failed reading keeps the last values this long.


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
        self.upload_pause = int(entry.options.get(CONF_UPLOAD_PAUSE, DEFAULT_UPLOAD_PAUSE))  # Seconds on each side; 0 = no pause.
        self.last_reading: dict = {}  # When the last reading started, how long it took and how it went.
        self._good_at: float | None = None
        self.pending: dict[str, int] = {}  # Changes on their way to the inverter.
        self.problems: dict[str, str] = {}  # Why the last change of a setting failed.
        self._last_request = 0.0
        self._sender: asyncio.Task | None = None
        self._metadata_cache: dict = {}
        self._capture_lock = asyncio.Lock()
        self.health = TelemetryHealth()
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_direct",
            update_interval=timedelta(seconds=max(10, interval)),
        )

    async def _async_update_data(self) -> dict:
        await self._wait_for_safe_window()  # Before taking the lock, so a change can still go out first.
        async with self._capture_lock:
            await self._wait_for_safe_window()
            started, begun = time.time(), time.monotonic()
            payload = problem = slowest = None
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
                slowest = max((b["elapsed_ms"] or 0 for b in snapshot["raw_blocks"]), default=None)
                payload = snapshot_payload(snapshot)
                if self.allow_settings:
                    await asyncio.sleep(1)
                    payload["settings"] = await self.hass.async_add_executor_job(
                        read_settings, self.host, self.port, self.unit_id
                    )
            except (OSError, ValueError, RuntimeError) as exc:
                payload, problem = None, str(exc) or type(exc).__name__
        old = self.data or {}
        if payload and any(set(old.get(part, {})) - set(payload.get(part, {})) for part in ("sensors", "settings")):
            problem = "Some values were missing"
        self.last_reading = {
            "started": dt_util.utc_from_timestamp(started).isoformat(),
            "seconds_into_5_minutes": round(started % 300, 1),
            "took": round(time.monotonic() - begun, 2),
            "slowest_answer_ms": slowest,
            "problem": problem,
        }
        if problem and self._good_at is not None and time.monotonic() - self._good_at < KEEP_SECONDS:
            _LOGGER.debug("Reading failed, keeping the last values: %s", problem)
            return old
        if payload is None:
            self.async_update_listeners()  # So every failed reading is recorded, not only the first.
            raise UpdateFailed(f"SolarMax direct read failed: {problem}")
        self._good_at = time.monotonic()
        self.health.observe(payload["sensors"])
        return payload

    async def _wait_for_safe_window(self, **budget: float) -> None:
        delay = seconds_until_safe_window(time.time(), quiet=self.upload_pause, **budget)
        if delay:
            _LOGGER.debug("Waiting %.0f seconds for the cloud quiet window", delay)
            await asyncio.sleep(delay)

    @property
    def shown_settings(self) -> dict[str, int]:
        return {**(self.data or {}).get("settings", {}), **self.pending}

    def request_setting(self, key: str, raw: int) -> None:
        """Queue a change. A newer value for the same setting replaces the one still waiting."""
        if not self.allow_settings:
            raise HomeAssistantError("Changing inverter settings is turned off")
        try:
            check_change(key, raw, self.shown_settings)
        except ValueError as exc:
            raise HomeAssistantError(str(exc)) from exc
        self.pending[key] = raw
        self.problems.pop(key, None)
        self._last_request = time.monotonic()
        self.async_update_listeners()
        if self._sender is None or self._sender.done():
            self._sender = self.config_entry.async_create_background_task(
                self.hass, self._send_pending(), f"{DOMAIN}_settings"
            )

    async def _send_pending(self) -> None:
        """Once nothing was pressed for a moment, send each setting's last value and read it back."""
        while self.pending:
            await asyncio.sleep(max(0, self._last_request + SETTLE_SECONDS - time.monotonic()))
            async with self._capture_lock:
                await self._wait_for_safe_window(budget=CHANGE_BUDGET_SECONDS)
                if time.monotonic() - self._last_request < SETTLE_SECONDS:
                    continue  # Still being changed.
                key, raw = next(iter(self.pending.items()))
                problem = settings = None
                try:
                    settings = await self.hass.async_add_executor_job(
                        write_setting, self.host, self.port, self.unit_id, key, raw
                    )
                except Exception as exc:  # noqa: BLE001 - whatever went wrong, stop showing the value as waiting
                    problem = str(exc)
                    _LOGGER.warning("Inverter setting not changed: %s", problem)
            if self.pending.get(key) == raw:
                del self.pending[key]
                if problem:
                    self.problems[key] = problem
                    persistent_notification.async_create(
                        self.hass, problem, "Inverter setting not changed", f"{DOMAIN}_{key}"
                    )
            if settings:
                self.data = {**self.data, "settings": settings}
            self.async_update_listeners()
