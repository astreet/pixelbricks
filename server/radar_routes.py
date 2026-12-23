"""Where the plane on the flight radar's card is flying from and to: FlightAware only (aeroapi.py, with your key).

The free community route tables go stale (an airline gives the flight number to another route), so they are not used.
Each lookup costs money, so only the plane on the card is looked up, only for airline flights, once per flight (kept on
disk, so a restart does not pay again), and no more than a daily number of them: the monthly cap is shared with the flight
tracker. The airline's name comes free, from adsbdb.
"""
import json
import re
import threading
import time

import adsb
import aeroapi
import config

CACHE = config.state_file("radar_routes.json")
FOUND_S, NONE_S, ERROR_S = 6 * 3600, 3600, 300     # how long an answer is kept, an empty one, and a failure
PER_DAY = 30                                       # lookups a day (about $4.50 a month), unless set otherwise
ASKING, NO_KEY, LIMIT, UNKNOWN = "", "Add FlightAware key to see routes", "route limit reached", "route unknown"     # short: a card row (NO_KEY scrolls)

_lock = threading.Lock()
_busy = set()
_data = None          # {"day", "used", "routes": {callsign: [until, route or None]}}


def _load():
    global _data
    if _data is None:
        try:
            _data = json.loads(CACHE.read_text())
        except (OSError, ValueError):
            _data = {}
        _data.setdefault("routes", {})
    today = time.strftime("%Y-%m-%d")
    if _data.get("day") != today:
        _data.update(day=today, used=0)
    return _data


def _save():
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    tmp = CACHE.with_suffix(".tmp")
    tmp.write_text(json.dumps(_data))
    tmp.replace(CACHE)


def per_day():
    v = config.section("planes").get("routes_per_day")
    return PER_DAY if v is None else int(v)


def parse(answer):
    """The route of the flight in the air now, from FlightAware's answer for a callsign, or None."""
    for f in (answer or {}).get("flights") or []:
        o, d = f.get("origin") or {}, f.get("destination") or {}
        if f.get("actual_off") and not f.get("actual_on") and not f.get("cancelled") and o.get("code_iata") and d.get("code_iata"):
            return {"origin": o["code_iata"], "dest": d["code_iata"], "flight": f.get("ident_iata") or ""}
    return None


def _ask(callsign):
    try:
        found, keep = parse(aeroapi.get(f"/flights/{callsign}", "flights")), None
        keep = FOUND_S if found else NONE_S
    except aeroapi.Unavailable:
        found, keep = None, ERROR_S
    with _lock:
        _load()["routes"][callsign] = [time.time() + keep, found]
        _data["routes"] = {k: v for k, v in _data["routes"].items() if v[0] > time.time()}
        _save()
        _busy.discard(callsign)


def _airline(callsign):
    """The airline's name, or "" (not known yet, or at all)."""
    def fetch(code):
        d = adsb._get(f"https://api.adsbdb.com/v0/airline/{code}").get("response")
        return d[0].get("name") if isinstance(d, list) and d else None
    return adsb._background("airline", callsign[:3], fetch, ttl_ok=7 * 86400) or ""


def lookup(callsign):
    """(route, note): route is {"origin", "dest", "flight", "airline"} with "origin" and "dest" None when not known, and
    note then says why. Starts the lookup in the background if one is due."""
    callsign = (callsign or "").upper()
    if not re.match(r"^[A-Z]{3}\d", callsign):              # not an airline flight: nothing to pay for
        return {"origin": None, "dest": None, "flight": "", "airline": ""}, UNKNOWN
    empty = {"origin": None, "dest": None, "flight": "", "airline": _airline(callsign)}
    if not aeroapi.available():
        return empty, NO_KEY
    with _lock:
        hit = _load()["routes"].get(callsign)
        if hit and hit[0] > time.time():
            return ({**empty, **hit[1]}, ASKING) if hit[1] else (empty, UNKNOWN)
        if callsign in _busy:
            return empty, ASKING
        if _data["used"] >= per_day():
            return empty, LIMIT
        _data["used"] += 1
        _busy.add(callsign)
    threading.Thread(target=_ask, args=(callsign,), daemon=True).start()
    return empty, ASKING
