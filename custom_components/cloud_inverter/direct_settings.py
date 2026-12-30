"""What the select, number, time and switch entities for inverter settings share."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_ALLOW_SETTINGS, CONF_SOURCE, SOURCE_DIRECT
from .direct_coordinator import DirectSolarMaxCoordinator
from .direct_profile.settings import SETTINGS, Setting
from .direct_sensor import direct_device_info


def add_settings(entry: ConfigEntry, add_entities, entity, *kinds: str) -> None:
    """Create the settings of these kinds, only when the user allowed changes."""
    if entry.data.get(CONF_SOURCE) == SOURCE_DIRECT and entry.options.get(CONF_ALLOW_SETTINGS):
        add_entities(entity(entry.runtime_data, entry, s) for s in SETTINGS.values() if s.kind in kinds)


class SettingEntity(CoordinatorEntity[DirectSolarMaxCoordinator]):
    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: DirectSolarMaxCoordinator, entry: ConfigEntry, setting: Setting) -> None:
        super().__init__(coordinator)
        self.setting = setting
        self._attr_name = setting.name
        self._attr_unique_id = f"{entry.entry_id}_setting_{setting.key}"
        self._attr_device_info = direct_device_info(coordinator, entry)

    @property
    def raw(self) -> int | None:
        return self.coordinator.data.get("settings", {}).get(self.setting.key)

    @property
    def available(self) -> bool:
        return super().available and self.raw is not None

    async def write(self, raw: int) -> None:
        await self.coordinator.async_write_setting(self.setting.key, raw)
