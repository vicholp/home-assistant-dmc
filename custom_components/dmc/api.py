"""Pure parsing of DMC payloads (no Home Assistant imports, unit-testable)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import re
from typing import Any
from zoneinfo import ZoneInfo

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


# ---------------------------------------------------------------- model forecast (WRF-DMC)

# The station network is in Chile: day boundaries are local days, the API speaks UTC.
CHILE_TZ = ZoneInfo("America/Santiago")
_RUN_KEY = re.compile(r"^(\d{2})_(\d{2})_(gfs|ecmwf)$")


@dataclass(frozen=True)
class DayForecast:
    day: date
    t_max: float | None
    t_min: float | None
    rain_mm: float | None
    first_hour: datetime  # local, first forecast hour that falls on this day
    last_hour: datetime
    hours: int


@dataclass(frozen=True)
class ModelForecast:
    run: datetime  # UTC start of the model run used
    source: str
    days: dict[date, DayForecast]


def _element(elementos: list[Any], sigla: str) -> dict[str, Any] | None:
    for e in elementos:
        if isinstance(e, dict) and isinstance(e.get("elemento"), dict) and e["elemento"].get("sigla") == sigla:
            return e
    return None


def _latest_run(element: dict[str, Any], source: str, created: datetime) -> tuple[str, datetime]:
    best: tuple[datetime, str] | None = None
    for key in element:
        m = _RUN_KEY.match(key)
        if not m or m.group(3) != source:
            continue
        try:
            run = created.replace(day=int(m.group(1)), hour=int(m.group(2)), minute=0, second=0, microsecond=0)
        except ValueError:
            # day does not exist in the creation month: it belongs to the previous one
            prev = created.replace(day=1) - timedelta(days=1)
            try:
                run = prev.replace(day=int(m.group(1)), hour=int(m.group(2)), minute=0, second=0, microsecond=0)
            except ValueError:
                continue
        if run > created:  # run day later than creation day => previous month
            prev = created.replace(day=1) - timedelta(days=1)
            try:
                run = prev.replace(day=int(m.group(1)), hour=int(m.group(2)), minute=0, second=0, microsecond=0)
            except ValueError:
                continue
        if best is None or run > best[0]:
            best = (run, key)
    if best is None:
        raise DmcDataError(f"no {source} run in model payload")
    return best[1], best[0]


def _series(element: dict[str, Any], key: str) -> dict[datetime, float]:
    run = element.get(key)
    points = run.get("valorPronosticado") if isinstance(run, dict) else None
    out: dict[datetime, float] = {}
    if isinstance(points, list):
        for p in points:
            try:
                ts = datetime.fromtimestamp(int(p["timeStamp"]), timezone.utc).astimezone(CHILE_TZ)
                out[ts] = float(p["valor"])
            except (KeyError, TypeError, ValueError):
                continue
    return out


def parse_model(payload: Any, source: str = "gfs") -> ModelForecast:
    """Latest run of one source, grouped by Chile-local day (hourly values)."""
    data = check_payload(payload)
    elementos = data.get("elementos")
    if not isinstance(elementos, list):
        raise DmcDataError("no elements in model payload")
    try:
        created = datetime.strptime(str(data.get("fechaCreacion")), "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError as err:
        raise DmcDataError("bad creation date in model payload") from err
    temp = _element(elementos, "T")
    if temp is None:
        raise DmcDataError("no temperature element in model payload")
    key, run = _latest_run(temp, source, created)
    t_series = _series(temp, key)
    if not t_series:
        raise DmcDataError("empty temperature series")
    rain_el = _element(elementos, "RRhh")
    r_series = _series(rain_el, key) if rain_el else {}
    days: dict[date, DayForecast] = {}
    for d in sorted({ts.date() for ts in t_series}):
        temps = {ts: v for ts, v in t_series.items() if ts.date() == d}
        rains = [v for ts, v in r_series.items() if ts.date() == d]
        days[d] = DayForecast(
            day=d,
            t_max=max(temps.values()),
            t_min=min(temps.values()),
            rain_mm=round(sum(rains), 2) if rains else None,
            first_hour=min(temps),
            last_hour=max(temps),
            hours=len(temps),
        )
    return ModelForecast(run=run, source=source, days=days)


def usable(day: DayForecast, metric: str, today: date) -> bool:
    """Whether the forecast covers enough of the day for this metric to be honest.

    A day that is only partly covered (the series starts at query time) would give a
    "max" or "min" that ignores hours already gone, so it is not reported.
    """
    if day.day > today:
        return day.hours >= 22
    if day.day < today:
        return False
    first = day.first_hour.hour
    return {"t_max": first <= 12, "t_min": first <= 6, "rain_mm": first <= 3}[metric]
