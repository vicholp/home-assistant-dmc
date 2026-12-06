"""Data coordinator for DMC Chile."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import logging

from aiohttp import ClientError
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import CHILE_TZ, DmcAuthError, DmcError, ModelForecast, Observation, parse_model, parse_recent, usable
from .const import (
    CONF_EMAIL,
    CONF_STATION,
    CONF_TOKEN,
    DEFAULT_SCAN_INTERVAL,
    CONF_SCAN_INTERVAL,
    DOMAIN,
    FORECAST_INTERVAL,
    FORECAST_SOURCE,
    MAX_OBSERVATION_AGE_HOURS,
    MODEL_URL,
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


METRICS = ("t_max", "t_min", "rain_mm")


@dataclass
class ForecastData:
    model: ModelForecast
    # local day -> metric -> value; None when the day was never covered enough to report it
    values: dict[date, dict[str, float | None]]


class DmcForecastCoordinator(DataUpdateCoordinator[ForecastData]):
    """WRF-DMC model forecast, by Chile-local day.

    The model series starts at query time, so a query made in the afternoon cannot give today's
    min. Values for a day are therefore kept (in memory) from the first fetch that covered enough of
    it, and only replaced by later fetches that also cover it. After a restart late in the day,
    today's values stay unknown rather than wrong.
    """

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{entry.data[CONF_STATION]}_forecast",
            config_entry=entry,
            update_interval=timedelta(seconds=FORECAST_INTERVAL),
        )
        self._station = entry.data[CONF_STATION]
        self._params = {"usuario": entry.data[CONF_EMAIL], "token": entry.data[CONF_TOKEN]}
        self._kept: dict[date, dict[str, float | None]] = {}

    async def _async_update_data(self) -> ForecastData:
        session = async_get_clientsession(self.hass)
        try:
            async with session.get(
                MODEL_URL.format(code=self._station),
                params=self._params,
                headers={"User-Agent": USER_AGENT},
                timeout=REQUEST_TIMEOUT,
            ) as resp:
                resp.raise_for_status()
                payload = await resp.json(content_type=None)
            model = parse_model(payload, FORECAST_SOURCE)
        except DmcAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except DmcError as err:
            raise UpdateFailed(f"Unexpected DMC model payload: {err}") from err
        except (ClientError, TimeoutError, ValueError) as err:
            raise UpdateFailed(f"Error fetching DMC model: {type(err).__name__}") from err
        today = datetime.now(CHILE_TZ).date()
        for day, fc in model.days.items():
            kept = self._kept.setdefault(day, {m: None for m in METRICS})
            for metric in METRICS:
                if usable(fc, metric, today):
                    kept[metric] = getattr(fc, metric)
        for old in [d for d in self._kept if d < today - timedelta(days=1)]:
            del self._kept[old]
        return ForecastData(model=model, values={d: dict(v) for d, v in self._kept.items()})
