"""This installation's settings: ~/.config/pixelbricks/config.json (made by setup; edit by hand too). Everything specific to
one home lives here, not in the code: where it is, its timezone, units, the night schedule, and which extra
plugin directories to load (private apps and tabs that are not part of the public repo).

    {
      "home": {"lat": 51.5, "lon": -0.12},           # where the panel is: the weather map's centre
      "timezone": "Europe/London",
      "default_app": "weather",                       # shown when nothing else is chosen
      "units": {"temp": "C", "clock": "24h"},          # or "F" and "12h" (set from the location's country)
      "metoffice": {"obs_station": "..."},            # optional; the keys are files in the same directory
      "schedule": {"off": "00:00", "on": "09:00"},    # optional; omit to leave the panel on
      "extra": ["~/path/to/private"]                  # optional; each may hold apps/, lib/ and plugins/
    }

JSON (not TOML) so it reads on the Python 3.9 that ships with macOS. Secrets (API token, signing key, API keys) are
separate files in the same directory, never in this one.
"""
import datetime
import json
from pathlib import Path

DIR = Path.home() / ".config" / "pixelbricks"
OLD_DIR = Path.home() / ".config" / "led-wall"   # the name before the project was called pixelbricks


def _migrate():
    """Move settings from the old folder name, leaving a link behind so anything still using the old path works."""
    if OLD_DIR.is_dir() and not OLD_DIR.is_symlink() and not DIR.exists():
        try:
            OLD_DIR.rename(DIR)
            OLD_DIR.symlink_to(DIR)
        except OSError:
            pass


_migrate()
FILE = DIR / "config.json"
SERVER_DIR = Path(__file__).resolve().parent   # server/
ROOT = SERVER_DIR.parent                        # the repo
DATA = SERVER_DIR / "data"

_cache = {"mtime": None, "data": {}}


class NotConfigured(LookupError):
    """A setting an app needs is missing from config.json (the app shows this instead of a picture)."""


def load():
    """The whole config (re-read when the file changes), {} if there is none yet."""
    try:
        m = FILE.stat().st_mtime
    except OSError:
        return {}
    if m != _cache["mtime"]:
        _cache.update(mtime=m, data=json.loads(FILE.read_text()))
    return _cache["data"]


def get(key, default=None):
    return load().get(key, default)


def home():
    """(lat, lon) of the panel's home. Raises NotConfigured if it has not been set."""
    h = get("home") or {}
    if "lat" not in h or "lon" not in h:
        raise NotConfigured("Set the location on the Setup tab")
    return float(h["lat"]), float(h["lon"])


def timezone():
    from zoneinfo import ZoneInfo
    return ZoneInfo(get("timezone") or "UTC")


def section(name):
    """A settings object such as "tube"; {} when absent."""
    return get(name) or {}


# Countries that show Fahrenheit and a 12-hour clock by default (the setup page sets "units" from the location's country)
IMPERIAL = {"US", "LR", "MM"}
TWELVE_HOUR = {"US", "CA", "AU", "NZ", "IN", "PH", "EG", "SA", "PK", "BD", "MY", "CO", "MX"}


def units_for(country):
    """The default units for a country code: {"temp": "C" | "F", "clock": "24h" | "12h", "distance": "km" | "mi"}."""
    c = (country or "").upper()
    return {"temp": "F" if c in IMPERIAL else "C", "clock": "12h" if c in TWELVE_HOUR else "24h",
            "distance": "mi" if c in IMPERIAL else "km"}


def units():
    """This installation's units, as units_for() gives them (config "units"; metric and 24-hour when unset)."""
    u = {"temp": "C", "clock": "24h", "distance": "km"}
    u.update({k: v for k, v in section("units").items() if k in u})
    return u


def temperature(celsius):
    """A temperature in this installation's unit, as shown on the panel: "7.3" (C, one decimal) or "45" (F, whole)."""
    if units()["temp"] == "F":
        return f"{round(celsius * 9 / 5 + 32)}"
    return f"{celsius:.1f}"


def clock(t, seconds=False):
    """Epoch time t as a clock time in the home time zone: "18:05", or "6:05PM" with a 12-hour clock."""
    d = datetime.datetime.fromtimestamp(t, timezone())
    if units()["clock"] == "12h":
        return d.strftime("%I:%M:%S" if seconds else "%I:%M").lstrip("0") + d.strftime("%p")
    return d.strftime("%H:%M:%S" if seconds else "%H:%M")


def schedule_times():
    """(off, on) as datetime.time, or None when there is no night schedule."""
    s = get("schedule")
    if not s:
        return None
    t = lambda v: datetime.time(*map(int, v.split(":")))
    return t(s["off"]), t(s["on"])


def update(**sections):
    """Change settings (the setup page): each keyword replaces that key, None removes it; everything else is kept.
    Written to a temporary file and renamed, so a crash never leaves half a file."""
    data = dict(load())
    for k, v in sections.items():
        if v is None:
            data.pop(k, None)
        else:
            data[k] = v
    DIR.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n")
    tmp.replace(FILE)
    return data


def state_file(name, old=None):
    """A file of this installation's state (not settings) in the config directory, so two copies of the server never
    share it. old: where it used to be kept; moved here the first time."""
    f = DIR / name
    if old is not None and old.exists() and not f.exists():
        DIR.mkdir(parents=True, exist_ok=True)
        old.replace(f)
    return f


def extra_dirs():
    """Extra plugin roots (absolute), in order; relative paths are relative to the repo."""
    return [(ROOT / Path(p).expanduser()).resolve() for p in get("extra") or []]
