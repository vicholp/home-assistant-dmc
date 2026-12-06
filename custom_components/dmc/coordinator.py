"""Data coordinator for DMC Chile."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging

from aiohttp import ClientError
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import DmcAuthError, DmcError, Observation, parse_recent
from .const import (
    CONF_EMAIL,
    CONF_STATION,
    CONF_TOKEN,
    DEFAULT_SCAN_INTERVAL,
    CONF_SCAN_INTERVAL,
    DOMAIN,
    MAX_OBSERVATION_AGE_HOURS,
    RECENT_URL,
    REQUEST_TIMEOUT,
    USER_AGENT,
)

_LOGGER = logging.getLogger(__name__)


class DmcCoordinator(DataUpdateCoordinator[Observation]):
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{entry.data[CONF_STATION]}",
            config_entry=entry,
            update_interval=timedelta(
                seconds=entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
            ),
        )
        self._station = entry.data[CONF_STATION]
        self._params = {"usuario": entry.data[CONF_EMAIL], "token": entry.data[CONF_TOKEN]}

    async def _async_update_data(self) -> Observation:
        session = async_get_clientsession(self.hass)
        try:
            async with session.get(
                RECENT_URL.format(code=self._station),
                params=self._params,
                headers={"User-Agent": USER_AGENT},
                timeout=REQUEST_TIMEOUT,
            ) as resp:
                resp.raise_for_status()
                payload = await resp.json(content_type=None)
            obs = parse_recent(payload)
        except DmcAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except DmcError as err:
            raise UpdateFailed(f"Unexpected DMC payload: {err}") from err
        except (ClientError, TimeoutError, ValueError) as err:
            # Never log the request URL: it carries the credentials.
            raise UpdateFailed(f"Error fetching DMC data: {type(err).__name__}") from err
        age = datetime.now(timezone.utc) - obs.observed_at
        if age > timedelta(hours=MAX_OBSERVATION_AGE_HOURS):
            raise UpdateFailed(f"Latest observation is stale ({obs.observed_at.isoformat()})")
        return obs
