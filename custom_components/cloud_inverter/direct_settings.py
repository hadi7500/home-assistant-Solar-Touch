"""What the select, number, time and switch entities for inverter settings share."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_ALLOW_SETTINGS
from .direct_coordinator import DirectSolarMaxCoordinator
from .direct_profile.settings import SETTINGS, Setting
from .direct_sensor import direct_device_info


def add_settings(entry: ConfigEntry, add_entities, entity, *kinds: str) -> None:
    """Create the settings of these kinds, only when the user allowed changes."""
    if entry.options.get(CONF_ALLOW_SETTINGS):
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
        """The value on its way to the inverter if there is one, else what the inverter holds."""
        return self.coordinator.shown_settings.get(self.setting.key)

    @property
    def extra_state_attributes(self) -> dict:
        key = self.setting.key
        return {"waiting": key in self.coordinator.pending, "problem": self.coordinator.problems.get(key)}

    @property
    def available(self) -> bool:
        return super().available and self.raw is not None

    async def write(self, raw: int) -> None:
        self.coordinator.request_setting(self.setting.key, raw)
