"""Inverter power and battery limits."""
from __future__ import annotations

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.const import PERCENTAGE, UnitOfPower

from .direct_settings import SettingEntity, add_settings


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    add_settings(entry, async_add_entities, SettingNumber, "percent", "watts")


class SettingNumber(SettingEntity, NumberEntity):
    _attr_mode = NumberMode.BOX
    _attr_native_step = 1

    def __init__(self, coordinator, entry, setting) -> None:
        super().__init__(coordinator, entry, setting)
        self._attr_native_min_value = setting.minimum
        self._attr_native_max_value = setting.maximum
        watts = setting.kind == "watts"
        self._attr_native_unit_of_measurement = UnitOfPower.WATT if watts else PERCENTAGE
        self._attr_device_class = NumberDeviceClass.POWER if watts else None

    @property
    def native_value(self) -> int | None:
        return self.raw

    async def async_set_native_value(self, value: float) -> None:
        await self.write(round(value))
