"""Config flow for DMC Chile."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from aiohttp import ClientError
from homeassistant.config_entries import ConfigEntry, ConfigFlow, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .api import DmcAuthError, DmcError, Station, parse_recent, parse_stations
from .const import (
    CONF_EMAIL,
    CONF_SCAN_INTERVAL,
    CONF_STATION,
    CONF_TOKEN,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MIN_SCAN_INTERVAL,
    RECENT_URL,
    REQUEST_TIMEOUT,
    STATIONS_URL,
    USER_AGENT,
)


async def _get_json(hass, url: str, params: dict[str, str] | None = None) -> Any:
    session = async_get_clientsession(hass)
    async with session.get(
        url, params=params, headers={"User-Agent": USER_AGENT}, timeout=REQUEST_TIMEOUT
    ) as resp:
        resp.raise_for_status()
        return await resp.json(content_type=None)


class DmcConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._email = ""
        self._token = ""
        self._stations: list[Station] = []

    async def _check_credentials(self, email: str, token: str, station: str) -> str | None:
        """Return an error key, or None when the credentials work for this station."""
        try:
            payload = await _get_json(
                self.hass, RECENT_URL.format(code=station), {"usuario": email, "token": token}
            )
            parse_recent(payload)
        except DmcAuthError:
            return "invalid_auth"
        except DmcError:
            return "no_data"
        except (ClientError, TimeoutError, ValueError):
            return "cannot_connect"
        return None

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        errors: dict[str, str] = {}
        if user_input is not None:
            self._email = user_input[CONF_EMAIL].strip()
            self._token = user_input[CONF_TOKEN].strip()
            try:
                self._stations = parse_stations(await _get_json(self.hass, STATIONS_URL))
            except (DmcError, ClientError, TimeoutError, ValueError):
                errors["base"] = "cannot_connect"
            else:
                return await self.async_step_station()
        schema = vol.Schema(
            {
                vol.Required(CONF_EMAIL, default=self._email): str,
                vol.Required(CONF_TOKEN): str,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_station(self, user_input: dict[str, Any] | None = None):
        errors: dict[str, str] = {}
        if user_input is not None:
            code = user_input[CONF_STATION]
            await self.async_set_unique_id(code)
            self._abort_if_unique_id_configured()
            if (err := await self._check_credentials(self._email, self._token, code)) is None:
                name = next(s.name for s in self._stations if s.code == code)
                return self.async_create_entry(
                    title=name,
                    data={CONF_EMAIL: self._email, CONF_TOKEN: self._token, CONF_STATION: code},
                )
            errors["base"] = err
        options = [SelectOptionDict(value=s.code, label=s.label) for s in self._stations]
        schema = vol.Schema(
            {
                vol.Required(CONF_STATION): SelectSelector(
                    SelectSelectorConfig(options=options, mode=SelectSelectorMode.DROPDOWN)
                )
            }
        )
        return self.async_show_form(step_id="station", data_schema=schema, errors=errors)

    async def async_step_reauth(self, entry_data: Mapping[str, Any]):
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None):
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            email, token = user_input[CONF_EMAIL].strip(), user_input[CONF_TOKEN].strip()
            if (err := await self._check_credentials(email, token, entry.data[CONF_STATION])) is None:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_EMAIL: email, CONF_TOKEN: token}
                )
            errors["base"] = err
        schema = vol.Schema(
            {
                vol.Required(CONF_EMAIL, default=entry.data[CONF_EMAIL]): str,
                vol.Required(CONF_TOKEN): str,
            }
        )
        return self.async_show_form(step_id="reauth_confirm", data_schema=schema, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return DmcOptionsFlow()


class DmcOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None):
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        current = self.config_entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        schema = vol.Schema(
            {
                vol.Required(CONF_SCAN_INTERVAL, default=current): vol.All(
                    vol.Coerce(int), vol.Range(min=MIN_SCAN_INTERVAL, max=3600)
                )
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
