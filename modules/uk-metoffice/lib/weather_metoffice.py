"""The UK's Met Office: warnings (metwarn.py), an hourly rain forecast and station temperatures, each with its own free
DataHub key, entered in the weather app's settings (offered when the location is in the UK). Without keys it does nothing.

A weather source module (docs/PLUGINS.md): the weather app uses every lib/weather_*.py it finds.
"""
import json
import threading
import time
import urllib.request

import config
import metwarn

UA = {"User-Agent": "pixelbricks/0.1 (weather)"}
_lock = threading.Lock()


def _only_for(cache, place, **empty):
    """Empty a cache that was filled for somewhere else (the location changed)."""
    with _lock:
        if cache.get("place") != place:
            cache.update(at=0.0, place=place, **empty)


# Met Office Weather DataHub, Site-Specific hourly forecast (free plan: 360 calls a day; cached 20 minutes = 72 a day).
MO_KEY_FILE = config.DIR / "metoffice_sitespecific_key"
MO_URL = "https://data.hub.api.metoffice.gov.uk/sitespecific/v0/point/hourly?latitude={lat}&longitude={lon}"
MO_TTL_S = 20 * 60
_mo = {"at": 0.0, "rows": None, "error": None}


def metoffice_hourly():
    """[(step epoch seconds, rain rate mm/h, chance of rain %)] at the top of each hour from the Met Office, or None if there has
    never been an answer. After a failure the last good rows are kept and the call is retried after two minutes."""
    from datetime import datetime, timezone
    _only_for(_mo, config.get("home"), rows=None, error=None)
    with _lock:
        age = time.time() - _mo["at"]
        if _mo["rows"] is not None and age < MO_TTL_S or _mo["error"] and age < 120:
            return _mo["rows"]
    try:
        lat, lon = config.home()
        req = urllib.request.Request(MO_URL.format(lat=lat, lon=lon), headers={**UA, "apikey": MO_KEY_FILE.read_text().strip()})
        with urllib.request.urlopen(req, timeout=10) as r:
            series = json.load(r)["features"][0]["properties"]["timeSeries"]
        rows = [(datetime.strptime(x["time"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc).timestamp(),
                 x["precipitationRate"], x["probOfPrecipitation"]) for x in series]
        with _lock:
            _mo.update(at=time.time(), rows=rows, error=None)
    except Exception as e:
        with _lock:
            _mo.update(at=time.time(), error=type(e).__name__)
    with _lock:
        return _mo["rows"]


# Met Office Land Observations: hourly readings from a weather station, past 48 hours. Only stations answer (a geohash with no station
# is a 404), so the nearest one to home is looked up first (once per home).
OBS_KEY_FILE = config.DIR / "metoffice_landobs_key"
OBS_TTL_S = 30 * 60                  # 48 calls a day of the 360 allowed
OBS_MAX_AGE_S = 90 * 60              # a reading more than this much older than the frame is not shown for it
_obs = {"at": 0.0, "rows": None, "error": None}


NEAREST_URL = "https://data.hub.api.metoffice.gov.uk/observation-land/1/nearest?lat={lat:.2f}&lon={lon:.2f}"
_station = {"at": 0.0, "id": None}


def station():
    """The observing station nearest home, or None (not found; asked again after ten minutes)."""
    home = config.home()
    _only_for(_station, home, id=None)
    with _lock:
        if _station["id"] or time.time() - _station["at"] < 600:
            return _station["id"]
    found = None
    try:
        req = urllib.request.Request(NEAREST_URL.format(lat=home[0], lon=home[1]), headers={**UA, "apikey": OBS_KEY_FILE.read_text().strip()})
        with urllib.request.urlopen(req, timeout=10) as r:
            found = json.load(r)[0]["geohash"]
    except Exception:
        pass
    with _lock:
        _station.update(at=time.time(), id=found)
    return found


def observed_temps():
    """[(reading time epoch, temperature C)] oldest first from the Met Office station, or None if there has never been an answer.
    Cached 30 minutes; after a failure the last good rows are kept and the call is retried after two minutes."""
    from datetime import datetime, timezone
    at = station()
    if not at:
        return None
    _only_for(_obs, at, rows=None, error=None)
    with _lock:
        age = time.time() - _obs["at"]
        if _obs["rows"] is not None and age < OBS_TTL_S or _obs["error"] and age < 120:
            return _obs["rows"]
    try:
        req = urllib.request.Request(f"https://data.hub.api.metoffice.gov.uk/observation-land/1/{at}",
                                     headers={**UA, "apikey": OBS_KEY_FILE.read_text().strip()})
        with urllib.request.urlopen(req, timeout=10) as r:
            d = json.load(r)
        rows = sorted((datetime.strptime(o["datetime"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp(), o["temperature"])
                      for o in d if o.get("temperature") is not None)
        with _lock:
            _obs.update(at=time.time(), rows=rows, error=None)
    except Exception as e:
        with _lock:
            _obs.update(at=time.time(), error=type(e).__name__)
    with _lock:
        return _obs["rows"]


def _in_uk():
    """Unknown counts as yes (a location saved before countries were recorded): the keys are what switch it on."""
    return ((config.get("home") or {}).get("country") or "GB") == "GB"


def warnings():
    return metwarn.at_home() if _in_uk() else []


def temps():
    return observed_temps() if _in_uk() and OBS_KEY_FILE.exists() else None


def hourly():
    return metoffice_hourly() if _in_uk() and MO_KEY_FILE.exists() else None


# What the weather app's settings show for this source. "shown": only for a location in the UK (or once keys are there).
SETUP = {
    "title": "Met Office (UK)",
    "note": "Optional: UK weather warnings, temperature readings and the chance of rain. The keys are free from the "
            "Met Office Weather DataHub (datahub.metoffice.gov.uk). They stay on this Mac.",
    "keys": {"metoffice_sitespecific_key": "Hourly rain forecast (Site-Specific)",
             "metoffice_landobs_key": "Temperature readings (Land Observations)",
             "metoffice_nswws_key": "Weather warnings (NSWWS)"},
    "shown": lambda: (config.get("home") or {}).get("country") == "GB" or any(f.exists() for f in (MO_KEY_FILE, OBS_KEY_FILE, metwarn.KEY_FILE)),
}
