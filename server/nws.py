"""US National Weather Service (api.weather.gov): free, no key or account, US locations only.

- Warnings (alerts) in force at home: the NWS's own answer for the point, so there is nothing to guess about the area.
- Temperature readings from the observing station nearest home (the first one the NWS lists for the point), measured,
  not a model's estimate.

Outside the US the NWS answers 404 for the point; then this module returns nothing and stays quiet (checked again only
when home changes). Everything is fetched in the background, so a scene never waits on the network.
"""
import json
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime

import config

API = "https://api.weather.gov"
UA = {"User-Agent": "pixelbricks/0.1 (github.com/astreet/pixelbricks)", "Accept": "application/geo+json"}
ALERTS_EVERY_S = 120
OBS_EVERY_S = 20 * 60
STATIONS = 4            # how many of the nearest stations to try
FRESH_S = 60 * 60       # a station whose newest temperature is older than this is passed over for the next
UPCOMING_S = 24 * 3600            # an alert that starts within a day is shown, marked "from"
# NWS severities onto the panel's three warning colours
LEVEL = {"Extreme": "RED", "Severe": "AMBER", "Moderate": "YELLOW", "Minor": "YELLOW"}
RANK = {"RED": 3, "AMBER": 2, "YELLOW": 1}

_lock = threading.Lock()
_state = {"home": None, "us": None, "stations": [], "station": None, "alerts": None, "alerts_at": 0.0, "obs": None, "obs_at": 0.0,
          "busy": False, "error": None}


def _get(path):
    req = urllib.request.Request(path if path.startswith("http") else API + path, headers=UA)
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)


def _t(s):
    try:
        return datetime.fromisoformat(s).timestamp() if s else None
    except ValueError:
        return None


def _point(lat, lon):
    """(in the US, the nearest few station ids) for home; (False, []) outside the US."""
    try:
        p = _get(f"/points/{lat:.4f},{lon:.4f}")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return False, []
        raise
    st = _get(p["properties"]["observationStations"])
    feats = st.get("features") or []
    return True, [f["properties"]["stationIdentifier"] for f in feats[:STATIONS]]


def _temps(station):
    """[(reading time epoch, temperature C)] oldest first from one station."""
    d = _get(f"/stations/{station}/observations?limit=48")
    rows = []
    for f in d.get("features") or []:
        p = f.get("properties") or {}
        v, t = (p.get("temperature") or {}).get("value"), _t(p.get("timestamp"))
        if v is not None and t:
            rows.append((t, float(v)))
    return sorted(rows)


def _readings(stations):
    """(station id, its readings) from the nearest station that is up to date (some report hours late), else from the
    one with the newest reading."""
    best, failed = (None, []), None
    for sid in stations:
        try:
            rows = _temps(sid)
        except Exception as e:
            failed = e
            continue
        if rows and (not best[1] or rows[-1][0] > best[1][-1][0]):
            best = (sid, rows)
        if rows and time.time() - rows[-1][0] <= FRESH_S:
            break
    if not best[1] and failed:
        raise failed
    return best


def _refresh(lat, lon):
    try:
        with _lock:
            home, us, stations = _state["home"], _state["us"], _state["stations"]
        if home != (lat, lon):
            us, stations = _point(lat, lon)
            with _lock:
                _state.update(home=(lat, lon), us=us, stations=stations, station=None, alerts=None, obs=None, alerts_at=0.0, obs_at=0.0)
        if not us:
            return
        now = time.time()
        if now - _state["alerts_at"] > ALERTS_EVERY_S:
            d = _get(f"/alerts/active?point={lat:.4f},{lon:.4f}")
            with _lock:
                _state.update(alerts=d.get("features") or [], alerts_at=time.time())
        if stations and now - _state["obs_at"] > OBS_EVERY_S:
            station, rows = _readings(stations)
            with _lock:
                _state.update(station=station, obs=rows, obs_at=time.time())
        with _lock:
            _state["error"] = None
    except Exception as e:      # keep what we had; try again next time
        with _lock:
            _state["error"] = f"{type(e).__name__}: {e}"[:120]
    finally:
        with _lock:
            _state["busy"] = False


def _current():
    """Whether what is held is for the home set now (after a move it is the old town's until the new answers come)."""
    try:
        return _state["home"] == config.home()
    except config.NotConfigured:
        return False


def _kick():
    """Start a background refresh if one is due."""
    try:
        lat, lon = config.home()
    except config.NotConfigured:
        return
    now = time.time()
    with _lock:
        due = (_state["home"] != (lat, lon) or
               _state["us"] and (now - _state["alerts_at"] > ALERTS_EVERY_S or now - _state["obs_at"] > OBS_EVERY_S))
        if _state["error"] and now - max(_state["alerts_at"], _state["obs_at"]) < 60:
            due = False                     # failing: not more than once a minute
        if not due or _state["busy"]:
            return
        _state["busy"] = True
    threading.Thread(target=_refresh, args=(lat, lon), daemon=True, name="nws").start()


def at_home(now=None):
    """Alerts in force at home or starting within a day, most severe first, in the weather app's warning form:
    [{level, label, from, to, active}] (label: the NWS event name, e.g. "Winter Storm Warning"). [] outside the US or
    until the first answer."""
    _kick()
    now = now or time.time()
    with _lock:
        feats = list(_state["alerts"] or []) if _current() else []
    out = []
    for f in feats:
        p = f.get("properties") or {}
        if p.get("status") != "Actual" or p.get("messageType") == "Cancel":
            continue
        start = _t(p.get("onset")) or _t(p.get("effective"))
        end = _t(p.get("ends")) or _t(p.get("expires"))
        if (end and end < now) or (start and start > now + UPCOMING_S):
            continue
        level = LEVEL.get(p.get("severity"), "YELLOW")
        out.append({"level": level, "label": p.get("event") or "Alert", "from": start, "to": end,
                    "active": not start or start <= now})
    out.sort(key=lambda w: (-RANK[w["level"]], not w["active"], w["from"] or 0))
    return out


def observed_temps():
    """[(reading time epoch, temperature C)] oldest first from the nearest NWS station, or None (outside the US, or no
    answer yet)."""
    _kick()
    with _lock:
        return list(_state["obs"]) if _state["obs"] and _current() else None


def temps_pending():
    """True while the first answer about temperatures for this home is still to come: not yet known whether it is in the
    US, or it is and no station has been read. False once one has, outside the US, or after a failure."""
    _kick()
    with _lock:
        if _state["error"]:
            return False
        if not _current() or _state["us"] is None:
            return True
        return bool(_state["us"]) and _state["obs"] is None


def status():
    with _lock:
        return {"us": _state["us"], "station": _state["station"], "error": _state["error"],
                "alerts": len(_state["alerts"]) if _state["alerts"] is not None else None}
