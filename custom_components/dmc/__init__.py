"""DMC Chile integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .const import DOMAIN
from .coordinator import DmcCoordinator, DmcForecastCoordinator

PLATFORMS = [Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    coordinator = DmcCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    # The forecast is a bonus: if it fails the entry still loads and only its sensors go unavailable.
    forecast = DmcForecastCoordinator(hass, entry)
    await forecast.async_refresh()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = {"observations": coordinator, "forecast": forecast}
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        hass.data[DOMAIN].pop(entry.entry_id)
    return unloaded


async def _async_reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
