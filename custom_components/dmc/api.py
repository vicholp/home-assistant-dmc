"""Pure parsing of DMC payloads (no Home Assistant imports, unit-testable)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import re
from typing import Any

_NUMBER = re.compile(r"^\s*(-?\d+(?:\.\d+)?)")


class DmcError(Exception):
    """Base error."""


class DmcAuthError(DmcError):
    """The API rejected the user/token."""


class DmcDataError(DmcError):
    """Unexpected payload or no data."""


@dataclass(frozen=True)
class Station:
    code: str
    name: str
    region: str
    latitude: float | None
    longitude: float | None
    altitude: float | None

    @property
    def label(self) -> str:
        return f"{self.name} ({self.region})" if self.region else self.name


@dataclass(frozen=True)
class Observation:
    observed_at: datetime  # timezone-aware UTC
    values: dict[str, float | None]


# JSON key -> (our key, the unit suffix we expect; a different unit is treated as "no data", never converted silently)
FIELDS: dict[str, tuple[str, str]] = {
    "temperatura": ("temperature", "°C"),
    "puntoDeRocio": ("dew_point", "°C"),
    "humedadRelativa": ("humidity", "%"),
    "presionEstacion": ("pressure_station", "hPas."),
    "presionNivelDelMar": ("pressure_sea_level", "hPas."),
    "aguaCaida6Horas": ("rain_6h", "mm"),
    "aguaCaida24Horas": ("rain_24h", "mm"),
    "fuerzaDelViento": ("wind_speed", "kt"),
    "fuerzaDelVientoPromedio10Minutos": ("wind_speed_10m_avg", "kt"),
    "direccionDelViento": ("wind_direction", "°"),
    "radiacionGlobalInst": ("solar_radiation", "Watt/m2"),
}


def parse_value(raw: Any, unit: str) -> float | None:
    """'15.6 °C' -> 15.6. None, empty, wrong unit or garbage -> None."""
    if not isinstance(raw, str):
        return None
    m = _NUMBER.match(raw)
    if not m or raw[m.end():].strip() != unit:
        return None
    return float(m.group(1))


def check_payload(payload: Any) -> dict[str, Any]:
    """Raise on the API's in-band errors (it answers HTTP 200 for everything)."""
    if not isinstance(payload, dict):
        raise DmcDataError("payload is not an object")
    if "mensaje" in payload and "usuario" in str(payload["mensaje"]).lower():
        raise DmcAuthError(str(payload["mensaje"]))
    if "error" in payload:
        raise DmcDataError(str(payload["error"]))
    return payload


def parse_stations(payload: Any) -> list[Station]:
    data = check_payload(payload).get("datosEstacion")
    if not isinstance(data, list) or not data:
        raise DmcDataError("no stations in payload")
    out: list[Station] = []
    for s in data:
        try:
            out.append(
                Station(
                    code=str(s["codigoNacional"]),
                    name=str(s["nombreEstacion"]).strip(),
                    region=str(s.get("NombreRegion", "")).strip(),
                    latitude=_float(s.get("latitud")),
                    longitude=_float(s.get("longitud")),
                    altitude=_float(s.get("altura")),
                )
            )
        except (KeyError, TypeError):
            continue
    if not out:
        raise DmcDataError("no parsable stations")
    return sorted(out, key=lambda s: s.label.lower())


def parse_recent(payload: Any) -> Observation:
    """Newest record by `momento`; do not assume the list order."""
    block = check_payload(payload).get("datosEstaciones")
    records = block.get("datos") if isinstance(block, dict) else None
    if not isinstance(records, list) or not records:
        raise DmcDataError("no recent records")
    best: tuple[datetime, dict[str, Any]] | None = None
    for r in records:
        try:
            ts = datetime.strptime(r["momento"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        except (KeyError, TypeError, ValueError):
            continue
        if best is None or ts > best[0]:
            best = (ts, r)
    if best is None:
        raise DmcDataError("no record with a valid timestamp")
    ts, rec = best
    values = {key: parse_value(rec.get(src), unit) for src, (key, unit) in FIELDS.items()}
    return Observation(observed_at=ts, values=values)


def _float(v: Any) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None
