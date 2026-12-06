"""Constants for DMC Chile."""

DOMAIN = "dmc"

BASE_URL = "https://climatologia.meteochile.gob.cl/application/servicios"
STATIONS_URL = f"{BASE_URL}/getEstacionesRedEma"
RECENT_URL = f"{BASE_URL}/getDatosRecientesEma/{{code}}"
# The DMC web server rejects non-browser User-Agents, so a plain browser-like prefix is required.
USER_AGENT = "Mozilla/5.0 (compatible; ha-dmc/0.1; +https://github.com/vicholp/home-assistant-dmc)"

CONF_EMAIL = "email"
CONF_TOKEN = "token"
CONF_STATION = "station"
CONF_SCAN_INTERVAL = "scan_interval"

DEFAULT_SCAN_INTERVAL = 600  # seconds
MIN_SCAN_INTERVAL = 300
REQUEST_TIMEOUT = 30
# An observation older than this is not "current": entities go unavailable instead of showing stale data.
MAX_OBSERVATION_AGE_HOURS = 6
