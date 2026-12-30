"""Inverter settings that are on or off."""
from __future__ import annotations

from homeassistant.components.switch import SwitchEntity

from .direct_settings import SettingEntity, add_settings


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    add_settings(entry, async_add_entities, SettingSwitch, "switch")


class SettingSwitch(SettingEntity, SwitchEntity):
    @property
    def is_on(self) -> bool | None:
        return None if self.raw is None else self.raw == 1

    async def async_turn_on(self, **kwargs) -> None:
        await self.write(1)

    async def async_turn_off(self, **kwargs) -> None:
        await self.write(0)
