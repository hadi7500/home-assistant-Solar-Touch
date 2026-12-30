"""Inverter settings with a fixed list of choices."""
from __future__ import annotations

from homeassistant.components.select import SelectEntity

from .direct_settings import SettingEntity, add_settings


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    add_settings(entry, async_add_entities, SettingSelect, "select")


class SettingSelect(SettingEntity, SelectEntity):
    @property
    def options(self) -> list[str]:
        return list(self.setting.options)

    @property
    def current_option(self) -> str | None:
        options = self.setting.options
        return options[self.raw] if self.raw is not None and self.raw < len(options) else None

    async def async_select_option(self, option: str) -> None:
        await self.write(self.setting.options.index(option))
