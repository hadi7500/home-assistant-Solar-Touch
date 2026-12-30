"""The Solar Touch integration."""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError

from .const import DOMAIN, CONF_DEVICE_LABEL, CONF_SOURCE, SOURCE_DIRECT
from .direct_coordinator import DirectSolarMaxCoordinator
from .device_naming import device_labels

PLATFORMS: list[Platform] = [
    Platform.SENSOR, Platform.SELECT, Platform.NUMBER, Platform.SWITCH, Platform.TIME,
]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Solar Touch from a config entry."""
    if entry.data.get(CONF_SOURCE) != SOURCE_DIRECT:
        raise ConfigEntryError("This version only reads the inverter over your own network; add it again by its IP address")
    # Persist a short device name once so additional inverters cannot renumber it.
    label = device_labels(hass.config_entries.async_entries(DOMAIN))[entry.entry_id]
    if entry.data.get(CONF_DEVICE_LABEL) != label:
        hass.config_entries.async_update_entry(entry, data={**entry.data, CONF_DEVICE_LABEL: label})
    coordinator = DirectSolarMaxCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
