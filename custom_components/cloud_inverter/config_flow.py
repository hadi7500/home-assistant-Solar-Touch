"""Config flow for Solar Touch integration."""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult

from .direct_config import direct_unique_id, parse_direct_settings, probe_direct_inverter
from .device_naming import next_device_label
from .const import (
    DOMAIN,
    CONF_SOURCE,
    SOURCE_DIRECT,
    CONF_HOST,
    CONF_PORT,
    CONF_UNIT_ID,
    CONF_SCAN_INTERVAL,
    CONF_DEVICE_LABEL,
    CONF_UPLOAD_PAUSE, DEFAULT_UPLOAD_PAUSE, CONF_ALLOW_SETTINGS,
    DEFAULT_DIRECT_PORT,
    DEFAULT_DIRECT_UNIT_ID,
    DEFAULT_DIRECT_SCAN_INTERVAL,
)

class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Solar Touch."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> config_entries.OptionsFlow:
        """Let users adjust the refresh interval after setup."""
        return CloudInverterOptionsFlow()

    def __init__(self):
        """Initialize the config flow."""
        self._direct_data: dict[str, Any] | None = None
        self._direct_probe_value: int | None = None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Only the local connection exists in this fork."""
        return await self.async_step_direct()

    async def async_step_direct(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Configure read-only Modbus collection inside Home Assistant."""
        errors: dict[str, str] = {}
        if user_input is not None:
            self._direct_data = None
            self._direct_probe_value = None
            try:
                host, port, unit_id = parse_direct_settings(
                    user_input[CONF_HOST], user_input[CONF_PORT], user_input[CONF_UNIT_ID]
                )
            except ValueError:
                errors["base"] = "invalid_direct_host"
            else:
                try:
                    probe_value = await self.hass.async_add_executor_job(
                        probe_direct_inverter, host, port, unit_id
                    )
                except (OSError, ConnectionError, TimeoutError):
                    errors["base"] = "cannot_read_direct"
                else:
                    await self.async_set_unique_id(direct_unique_id(host, port, unit_id))
                    self._abort_if_unique_id_configured()
                    self._direct_data = {
                        CONF_SOURCE: SOURCE_DIRECT,
                        CONF_HOST: host,
                        CONF_PORT: port,
                        CONF_UNIT_ID: unit_id,
                        CONF_SCAN_INTERVAL: int(user_input[CONF_SCAN_INTERVAL]),
                    }
                    self._direct_probe_value = probe_value
                    return await self.async_step_direct_confirm()
        return self.async_show_form(
            step_id="direct",
            data_schema=vol.Schema({
                vol.Required(CONF_HOST, default=(user_input or {}).get(CONF_HOST, "192.168.50.10")): str,
                vol.Required(CONF_PORT, default=(user_input or {}).get(CONF_PORT, DEFAULT_DIRECT_PORT)):
                    vol.All(vol.Coerce(int), vol.Range(min=1, max=65535)),
                vol.Required(CONF_UNIT_ID, default=(user_input or {}).get(CONF_UNIT_ID, DEFAULT_DIRECT_UNIT_ID)):
                    vol.All(vol.Coerce(int), vol.Range(min=0, max=255)),
                vol.Required(
                    CONF_SCAN_INTERVAL,
                    default=(user_input or {}).get(CONF_SCAN_INTERVAL, DEFAULT_DIRECT_SCAN_INTERVAL),
                ): vol.All(vol.Coerce(int), vol.Range(min=10, max=900)),
            }),
            errors=errors,
        )

    async def async_step_direct_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Create the entry only after the user sees a successful Modbus check."""
        if self._direct_data is None:
            return await self.async_step_direct()
        if user_input is not None:
            label = next_device_label(self._async_current_entries())
            return self.async_create_entry(
                title=f"{label} (LAN)",
                data={**self._direct_data, CONF_DEVICE_LABEL: label},
            )
        return self.async_show_form(
            step_id="direct_confirm",
            data_schema=vol.Schema({}),
            description_placeholders={
                "host": self._direct_data[CONF_HOST],
                "port": str(self._direct_data[CONF_PORT]),
                "unit_id": str(self._direct_data[CONF_UNIT_ID]),
                "register_value": str(self._direct_probe_value),
            },
        )


class CloudInverterOptionsFlow(config_entries.OptionsFlowWithReload):
    """Connection, refresh interval, and whether settings may be changed."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                host, port, unit_id = parse_direct_settings(
                    user_input[CONF_HOST], user_input[CONF_PORT], user_input[CONF_UNIT_ID]
                )
                await self.hass.async_add_executor_job(probe_direct_inverter, host, port, unit_id)
            except ValueError:
                errors["base"] = "invalid_direct_host"
            except OSError:  # ConnectionError and TimeoutError included
                errors["base"] = "cannot_read_direct"
            else:
                return self.async_create_entry(data={
                    CONF_HOST: host, CONF_PORT: port, CONF_UNIT_ID: unit_id,
                    CONF_SCAN_INTERVAL: int(user_input[CONF_SCAN_INTERVAL]),
                    CONF_ALLOW_SETTINGS: user_input[CONF_ALLOW_SETTINGS],
                    CONF_UPLOAD_PAUSE: int(user_input[CONF_UPLOAD_PAUSE]),
                })

        now = {
            CONF_UNIT_ID: DEFAULT_DIRECT_UNIT_ID, CONF_SCAN_INTERVAL: DEFAULT_DIRECT_SCAN_INTERVAL,
            CONF_ALLOW_SETTINGS: False, CONF_UPLOAD_PAUSE: DEFAULT_UPLOAD_PAUSE,
            **self.config_entry.data, **self.config_entry.options, **(user_input or {}),
        }
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({
                vol.Required(CONF_HOST, default=now[CONF_HOST]): str,
                vol.Required(CONF_PORT, default=now[CONF_PORT]):
                    vol.All(vol.Coerce(int), vol.Range(min=1, max=65535)),
                vol.Required(CONF_UNIT_ID, default=now[CONF_UNIT_ID]):
                    vol.All(vol.Coerce(int), vol.Range(min=0, max=255)),
                vol.Required(CONF_ALLOW_SETTINGS, default=now[CONF_ALLOW_SETTINGS]): bool,
                vol.Required(CONF_SCAN_INTERVAL, default=now[CONF_SCAN_INTERVAL]):
                    vol.All(vol.Coerce(int), vol.Range(min=10, max=900)),
                vol.Required(CONF_UPLOAD_PAUSE, default=now[CONF_UPLOAD_PAUSE]):
                    vol.All(vol.Coerce(int), vol.Range(min=0, max=90)),
            }),
            errors=errors,
        )
