import importlib.util
import pathlib
import sys
import unittest
from datetime import datetime, timezone

_p = pathlib.Path(__file__).parent.parent / "custom_components/dmc/api.py"
_spec = importlib.util.spec_from_file_location("dmc_api", _p)
api = importlib.util.module_from_spec(_spec)
sys.modules["dmc_api"] = api
_spec.loader.exec_module(api)


def rec(momento, **kw):
    base = {"momento": momento, "temperatura": "15.6 °C", "puntoDeRocio": "10.0 °C", "humedadRelativa": "69 %",
            "presionEstacion": "955.6 hPas.", "presionNivelDelMar": "1017.1 hPas.", "aguaCaida6Horas": "0.0 mm",
            "aguaCaida24Horas": "1.2 mm", "fuerzaDelViento": "0.5 kt", "fuerzaDelVientoPromedio10Minutos": "2.0 kt",
            "direccionDelViento": "192 °", "radiacionGlobalInst": " 0.000 Watt/m2"}
    base.update(kw)
    return base


def recent(*records):
    return {"datosEstaciones": {"estacion": {"codigoNacional": "1"}, "datos": list(records)}}


class ParseValueTest(unittest.TestCase):
    def test_units(self):
        self.assertEqual(api.parse_value("15.6 °C", "°C"), 15.6)
        self.assertEqual(api.parse_value("-3.2 °C", "°C"), -3.2)
        self.assertEqual(api.parse_value(" 0.000 Watt/m2", "Watt/m2"), 0.0)
        self.assertEqual(api.parse_value("46 %", "%"), 46.0)

    def test_missing_or_unexpected_is_none(self):
        self.assertIsNone(api.parse_value(None, "°C"))
        self.assertIsNone(api.parse_value("", "°C"))
        self.assertIsNone(api.parse_value("abc", "°C"))
        self.assertIsNone(api.parse_value("15.6 °F", "°C"))  # wrong unit: never converted silently
        self.assertIsNone(api.parse_value(15.6, "°C"))


class ParseRecentTest(unittest.TestCase):
    def test_picks_newest_regardless_of_order(self):
        old, new = rec("2026-12-06 04:26:00", temperatura="10.0 °C"), rec("2026-12-06 15:25:00", temperatura="23.4 °C")
        for order in ((old, new), (new, old)):
            obs = api.parse_recent(recent(*order))
            self.assertEqual(obs.values["temperature"], 23.4)
            self.assertEqual(obs.observed_at, datetime(2026, 12, 6, 15, 25, tzinfo=timezone.utc))

    def test_values(self):
        v = api.parse_recent(recent(rec("2026-12-06 15:25:00"))).values
        self.assertEqual(v["humidity"], 69.0)
        self.assertEqual(v["wind_direction"], 192.0)
        self.assertEqual(v["rain_24h"], 1.2)

    def test_null_field_is_none(self):
        v = api.parse_recent(recent(rec("2026-12-06 15:25:00", temperatura=None))).values
        self.assertIsNone(v["temperature"])

    def test_bad_timestamp_skipped_and_all_bad_raises(self):
        obs = api.parse_recent(recent(rec("garbage"), rec("2026-12-06 15:25:00")))
        self.assertEqual(obs.observed_at.hour, 15)
        with self.assertRaises(api.DmcDataError):
            api.parse_recent(recent(rec("garbage")))

    def test_empty(self):
        with self.assertRaises(api.DmcDataError):
            api.parse_recent(recent())
        with self.assertRaises(api.DmcDataError):
            api.parse_recent({})


class ErrorsTest(unittest.TestCase):
    def test_auth_message(self):
        with self.assertRaises(api.DmcAuthError):
            api.parse_recent({"momento": "x", "mensaje": "False indicar el usuario y/o el token de consulta"})

    def test_error_key(self):
        with self.assertRaises(api.DmcDataError):
            api.parse_recent({"error": "Información no disponible"})

    def test_not_object(self):
        with self.assertRaises(api.DmcDataError):
            api.parse_recent([])


class ParseStationsTest(unittest.TestCase):
    def test_sorted_and_labeled(self):
        p = {"datosEstacion": [
            {"codigoNacional": 2, "nombreEstacion": "Zeta", "NombreRegion": "R2", "latitud": "-1.5", "longitud": "x", "altura": 5},
            {"codigoNacional": 1, "nombreEstacion": "Alfa ", "NombreRegion": "R1", "latitud": "-1.5", "longitud": "2", "altura": 5},
            {"nombreEstacion": "sin codigo"},
        ]}
        s = api.parse_stations(p)
        self.assertEqual([x.code for x in s], ["1", "2"])
        self.assertEqual(s[0].label, "Alfa (R1)")
        self.assertIsNone(s[1].longitude)

    def test_empty_raises(self):
        with self.assertRaises(api.DmcDataError):
            api.parse_stations({"datosEstacion": []})



def model(first_utc, hours, temps=None, rains=None, created="2026-12-06 11:00:00", run_key="06_00_gfs", extra=None):
    base = int(datetime.strptime(first_utc, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc).timestamp())
    def pts(vals):
        return [{"timeStamp": base + 3600 * i, "fecha": "x", "valor": str(vals[i % len(vals)])} for i in range(hours)]
    t = {"elemento": {"sigla": "T"}, run_key: {"valorPronosticado": pts(temps or [20.0])}}
    r = {"elemento": {"sigla": "RRhh"}, run_key: {"valorPronosticado": pts(rains or [0.0])}}
    for k, v in (extra or {}).items():
        t[k] = {"valorPronosticado": pts(v)}
    return {"fechaCreacion": created, "elementos": [t, r]}


class ParseModelTest(unittest.TestCase):
    def test_groups_by_local_day_and_aggregates(self):
        # starts 2026-12-06 03:00 UTC = 00:00 Chile (UTC-3 in December), 48 h
        temps = [10.0] * 12 + [25.0] + [15.0] * 35
        f = api.parse_model(model("2026-12-06 03:00", 48, temps=temps))
        d6 = f.days[datetime(2026, 12, 6).date()]
        self.assertEqual((d6.t_max, d6.t_min, d6.hours), (25.0, 10.0, 24))
        self.assertEqual(d6.first_hour.hour, 0)
        self.assertEqual(f.days[datetime(2026, 12, 7).date()].t_max, 15.0)

    def test_rain_is_summed_per_day(self):
        f = api.parse_model(model("2026-12-06 03:00", 48, rains=[0.5, 0.0]))
        self.assertEqual(f.days[datetime(2026, 12, 6).date()].rain_mm, 6.0)

    def test_picks_latest_run_of_source(self):
        p = model("2026-12-06 03:00", 3, temps=[1.0], run_key="05_12_gfs", extra={"06_00_gfs": [9.0], "06_00_ecmwf": [5.0]})
        f = api.parse_model(p, "gfs")
        self.assertEqual(f.days[datetime(2026, 12, 6).date()].t_max, 9.0)
        self.assertEqual(f.run, datetime(2026, 12, 6, 0, tzinfo=timezone.utc))
        self.assertEqual(api.parse_model(p, "ecmwf").days[datetime(2026, 12, 6).date()].t_max, 5.0)

    def test_run_day_wraps_to_previous_month(self):
        p = model("2026-12-01 03:00", 3, created="2026-12-01 05:00:00", run_key="30_12_gfs")
        self.assertEqual(api.parse_model(p).run, datetime(2026, 11, 30, 12, tzinfo=timezone.utc))

    def test_errors(self):
        with self.assertRaises(api.DmcDataError):
            api.parse_model({"fechaCreacion": "2026-12-06 11:00:00", "elementos": []})
        with self.assertRaises(api.DmcDataError):
            api.parse_model(model("2026-12-06 03:00", 3, run_key="06_00_ecmwf"), "gfs")
        with self.assertRaises(api.DmcAuthError):
            api.parse_model({"mensaje": "Token no corresponde al creado para su usuario"})


class UsableTest(unittest.TestCase):
    today = datetime(2026, 12, 6).date()

    def day(self, first_utc, hours):
        f = api.parse_model(model(first_utc, hours))
        return f.days[self.today], f.days

    def test_full_today_all_usable(self):
        d, _ = self.day("2026-12-06 03:00", 48)
        for m in ("t_max", "t_min", "rain_mm"):
            self.assertTrue(api.usable(d, m, self.today))

    def test_partial_today_depends_on_metric(self):
        d, _ = self.day("2026-12-06 13:00", 48)  # starts 10:00 local
        self.assertTrue(api.usable(d, "t_max", self.today))
        self.assertFalse(api.usable(d, "t_min", self.today))
        self.assertFalse(api.usable(d, "rain_mm", self.today))
        late, _ = self.day("2026-12-06 20:00", 48)  # starts 17:00 local
        self.assertFalse(api.usable(late, "t_max", self.today))

    def test_future_day_needs_nearly_full_coverage(self):
        _, days = self.day("2026-12-06 13:00", 30)  # tomorrow gets only part
        tomorrow = days[datetime(2026, 12, 7).date()]
        self.assertFalse(api.usable(tomorrow, "t_max", self.today))
        _, days = self.day("2026-12-06 13:00", 48)
        self.assertTrue(api.usable(days[datetime(2026, 12, 7).date()], "t_max", self.today))

    def test_past_day_never_usable(self):
        d, _ = self.day("2026-12-06 03:00", 48)
        self.assertFalse(api.usable(d, "t_max", datetime(2026, 12, 7).date()))


if __name__ == "__main__":
    unittest.main()
