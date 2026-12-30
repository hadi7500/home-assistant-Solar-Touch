"""Inverter schedule times."""
from __future__ import annotations

from datetime import time

from homeassistant.components.time import TimeEntity

from .direct_settings import SettingEntity, add_settings


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    add_settings(entry, async_add_entities, SettingTime, "time")


class SettingTime(SettingEntity, TimeEntity):
    @property
    def native_value(self) -> time | None:
        try:
            return None if self.raw is None else time(self.raw >> 8, self.raw & 0xFF)
        except ValueError:  # An unset schedule can hold an impossible time.
            return None

    async def async_set_value(self, value: time) -> None:
        await self.write(value.hour << 8 | value.minute)
