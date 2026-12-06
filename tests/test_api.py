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


if __name__ == "__main__":
    unittest.main()
