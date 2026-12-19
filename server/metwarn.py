"""Met Office National Severe Weather Warning Service (NSWWS) warnings that cover home.

The Weather DataHub serves an Atom feed whose `related` link is the current snapshot of all issued warnings (GeoJSON, a
MultiPolygon per warning). A warning counts for us only if home is inside its polygon, so there is nothing to guess: the
area is the Met Office's own. The feed is polled every two minutes in the background and the snapshot is only fetched
when its link changes. The key is in ~/.config/pixelbricks/metoffice_nswws_key.
"""
import json
import re
import threading
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import config

KEY_FILE = config.DIR / "metoffice_nswws_key"
FEED = "https://data.hub.api.metoffice.gov.uk/nswws/v1.1/objects/feed"
POLL_S = 120
UPCOMING_S = 24 * 3600     # a warning that starts within a day is shown, marked "from"
RANK = {"RED": 3, "AMBER": 2, "YELLOW": 1}

_lock = threading.Lock()
_state = {"at": 0.0, "href": None, "features": None, "error": None, "busy": False}


def _get(url):
    req = urllib.request.Request(url, headers={"apikey": KEY_FILE.read_text().strip(), "User-Agent": "pixelbricks/0.1 (personal LED display)"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return r.read()


def _refresh():
    try:
        feed = _get(FEED).decode("utf-8")
        m = re.search(r'rel="related"[^>]*href="([^"]+)"', feed)
        if not m:
            raise ValueError("no snapshot link in feed")
        href = m.group(1)
        with _lock:
            same = href == _state["href"] and _state["features"] is not None
        feats = None if same else json.loads(_get(href))["features"]
        with _lock:
            if feats is not None:
                _state.update(href=href, features=feats)
            _state.update(at=time.time(), error=None)
    except Exception as e:
        with _lock:
            _state.update(at=time.time(), error=type(e).__name__)      # keep the last good snapshot; retry on the next poll
    finally:
        with _lock:
            _state["busy"] = False


def _ring_has(ring, lon, lat):
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def _covers(geom, lat, lon):
    """Is the point inside this GeoJSON Polygon / MultiPolygon (outer ring in, holes out)?"""
    polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
    for poly in polys:
        if _ring_has(poly[0], lon, lat) and not any(_ring_has(h, lon, lat) for h in poly[1:]):
            return True
    return False


def _t(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp() if s else None


def at_home(now=None):
    """Warnings covering home that are in force or start within a day, most severe first: [{level, types, from, to, active}].
    Starts the background refresh when the snapshot is stale; returns [] until the first one has arrived."""
    if not KEY_FILE.exists():      # optional: no key, no Met Office warnings
        return []
    now = now or time.time()
    with _lock:
        stale = now - _state["at"] > POLL_S and not _state["busy"]
        if stale:
            _state["busy"] = True
        feats = _state["features"] or []
    if stale:
        threading.Thread(target=_refresh, daemon=True, name="nswws").start()
    out = []
    for f in feats:
        p = f.get("properties") or {}
        if p.get("warningStatus") != "ISSUED" or p.get("warningLevel") not in RANK:
            continue
        start, end = _t(p.get("validFromDate")), _t(p.get("validToDate"))
        if (end and end < now) or (start and start > now + UPCOMING_S):
            continue
        if not _covers(f["geometry"], *config.home()):
            continue
        out.append({"level": p["warningLevel"], "types": p.get("weatherType") or [], "from": start, "to": end,
                    "active": not start or start <= now})
    out.sort(key=lambda w: (-RANK[w["level"]], not w["active"], w["from"] or 0))
    return out


def status():
    with _lock:
        return {"age_s": round(time.time() - _state["at"]) if _state["at"] else None, "error": _state["error"],
                "warnings": len(_state["features"]) if _state["features"] is not None else None}
