"""Following one flight, from the gate to two hours after it lands, for the `flight` app.

Sources, cheapest first:
  - the free ADS-B feeds by callsign (adsb.py), polled every POLL_S while the app is shown, more often when the plane
    is low (taking off, landing, taxiing). Over the oceans they have gaps: there are no receivers out there.
  - FlightAware AeroAPI (aeroapi.py, charged per call inside its monthly cap): the flight record at the start, and again
    as often as _due_info says (most often around take-off and landing, for their times and the ETA); the filed route
    (the way ahead on the globe); the track flown so far if it is already in the air; and a position only when the free
    feeds have had nothing for STALE_S. FlightAware's "projected" positions are its estimates, not reports: never used.
Nothing is filled in: no ETA means none is shown, no filed route means only the direction to the destination is drawn
(dotted, as the plane will not fly exactly that).

State is kept in ~/.config/pixelbricks/flight.json, so a restart carries on with the same flight.
"""
import json
import math
import threading
import time
from datetime import datetime

import adsb
import aeroapi
import config
import panel

STATE_FILE = config.state_file("flight.json")
APP = "flight"
POLL_S = 30
LOW_POLL_S = 10
LOW_FT = 10000
INFO_EVERY_S = 30 * 60
EDGE_INFO_EVERY_S = 5 * 60
EDGE_DEP_S, EDGE_ARR_S = 15 * 60, 20 * 60
SEEN_INFO_EVERY_S = 2 * 60
NEAR_DEST_KM = 80
TAXI_FOLLOW_S = 30 * 60
PARKED_S = 5 * 60
MOVING_KT = 3
LANDED_KM = 8
STALE_S = 10 * 60
FA_POSITION_EVERY_S = 20 * 60
LANDED_SHOW_S = 2 * 3600
PATH_STEP_DEG = 2.0
PATH_MAX = 240

_lock = threading.Lock()
_busy = {"refresh": False}
_state = {"s": None}


def _ts(iso):
    if not iso:
        return None
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _load():
    if _state["s"] is None:
        try:
            _state["s"] = json.loads(STATE_FILE.read_text())
        except (OSError, ValueError):
            _state["s"] = {}
    return _state["s"]


def _save(s):
    _state["s"] = s
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(s))
    tmp.replace(STATE_FILE)


def _pick(flights, now):
    """The one to follow: in the air, else the next departure within 36 h, else one that landed within LANDED_SHOW_S."""
    live = [f for f in flights if not f.get("cancelled")]
    air = [f for f in live if f.get("actual_off") and not f.get("actual_on")]
    if air:
        return air[0]
    soon = sorted((f for f in live if not f.get("actual_off") and now - 3600 < (_ts(f.get("scheduled_out")) or 0) < now + 36 * 3600),
                  key=lambda f: _ts(f.get("scheduled_out")))
    if soon:
        return soon[0]
    landed = [f for f in live if f.get("actual_on") and now - (_ts(f["actual_on"]) or 0) < LANDED_SHOW_S]
    return landed[0] if landed else None


def _record(f):
    o, d = f.get("origin") or {}, f.get("destination") or {}
    side = lambda a: {"iata": a.get("code_iata") or a.get("code") or "", "icao": a.get("code_icao") or "",
                      "city": a.get("city") or "", "name": a.get("name") or ""}
    return {"fa_id": f.get("fa_flight_id"), "ident": f.get("ident_iata") or f.get("ident"),
            "callsign": f.get("ident_icao") or f.get("ident"), "operator": f.get("operator_icao") or "",
            "type": f.get("aircraft_type") or "", "reg": f.get("registration") or "",
            "origin": side(o), "dest": side(d), "status": f.get("status") or "",
            "sched_out": _ts(f.get("scheduled_out")), "est_out": _ts(f.get("estimated_out")), "out": _ts(f.get("actual_out")),
            "off": _ts(f.get("actual_off")), "sched_on": _ts(f.get("scheduled_on")), "est_on": _ts(f.get("estimated_on")),
            "on": _ts(f.get("actual_on"))}


def _airport_coords(rec):
    for k in ("origin", "dest"):
        a = adsb.airport(rec[k].get("icao"))
        if a:
            rec[k].update(lat=a["lat"], lon=a["lon"])


def start(ident):
    """Track a flight by its number (UA123, UAL123). Switches the panel to the flight app. Raises ValueError if
    FlightAware has no current or upcoming flight for it, LookupError if FlightAware cannot be asked."""
    ident = "".join(ident.split()).upper()
    if not (2 <= len(ident) <= 8 and ident.isalnum()):
        raise ValueError("that does not look like a flight number")
    now = time.time()
    try:
        d = aeroapi.get(f"/flights/{ident}", "flights")
    except aeroapi.Unavailable as e:
        raise LookupError(str(e))
    f = _pick((d or {}).get("flights") or [], now)
    if not f:
        raise ValueError(f"no current or upcoming flight {ident}")
    rec = _record(f)
    _airport_coords(rec)
    s = {"ident": ident, "started": now, "flight": rec, "info_at": now, "fixes": [], "track": [], "pos": None,
         "fa_pos_at": 0, "tick_at": 0}
    _fetch_route(s)
    if rec["off"] and not rec["on"]:       # already flying: what it has flown so far
        try:
            t = aeroapi.get(f"/flights/{rec['fa_id']}/track", "track")
            s["track"] = [[_ts(p["timestamp"]), p["latitude"], p["longitude"], (p.get("altitude") or 0) * 100, p.get("groundspeed")]
                          for p in (t or {}).get("positions", []) if p.get("update_type") != "P"]
        except aeroapi.Unavailable:
            pass
        if s["track"]:
            t_, la, lo, alt, gs = s["track"][-1]
            s["pos"] = {"t": t_, "lat": la, "lon": lo, "alt": alt, "gs": gs, "track": None, "src": "flightaware"}
    prev = panel.panel_app()
    s["prev_app"] = prev if prev != APP else (_load().get("prev_app") or panel.default_app())
    with _lock:
        _save(s)
    panel.set_panel_app(APP)
    return summary()


def stop():
    """Stop tracking; the panel goes back to what it showed before (if it is still showing the flight)."""
    with _lock:
        prev = _load().get("prev_app") or panel.default_app()
        _save({})
    if panel.panel_app() == APP:
        panel.set_panel_app(prev)


def _fetch_route(s):
    rec = s["flight"]
    try:
        r = aeroapi.get(f"/flights/{rec['fa_id']}/route", "route")
    except aeroapi.Unavailable:
        return
    # A fix is placed by its name alone, and some names are used twice in the world, so a fix nearer the origin than one
    # before it (FlightAware's own distance going back down along the route) is dropped.
    fixes, furthest = [], 0
    for x in (r or {}).get("fixes", []):
        d = x.get("distance_from_origin")
        if x.get("latitude") is None or (d is not None and d < furthest):
            continue
        furthest = max(furthest, d or 0)
        fixes.append([x["latitude"], x["longitude"]])
    ends = [[a["lat"], a["lon"]] for a in (rec["origin"], rec["dest"]) if "lat" in a]
    if not any(all(km(p, e) > 10 for e in ends) for p in fixes):
        fixes = []                          # only the two airports: no route
    s["fixes"] = fixes


def _poll_free(s, now):
    try:
        a = adsb.by_callsign(s["flight"]["callsign"])
    except adsb.Unavailable:
        return
    if not a:
        return
    t = now - a["age"]
    pos = {"t": t, "lat": a["lat"], "lon": a["lon"], "alt": a["alt"] or 0, "gs": a["gs"], "track": a["track"],
           "ground": a["ground"], "src": "adsb"}
    if not s["pos"] or t > s["pos"]["t"]:
        s["pos"] = pos
        s["track"].append([t, pos["lat"], pos["lon"], pos["alt"], pos["gs"]])
        if (pos["gs"] or 0) >= MOVING_KT:
            s["moving_at"] = t
    f = s["flight"]
    if f["off"] and not f["on"] and pos["ground"] and (_dest_km(s, pos) or 99) < LANDED_KM:
        f["on"], f["on_src"] = t, "adsb"     # its own transponder: on the ground at the destination


def _poll_fa_position(s, now):
    s["fa_pos_at"] = now
    try:
        p = ((aeroapi.get(f"/flights/{s['flight']['fa_id']}/position", "position") or {}).get("last_position"))
    except aeroapi.Unavailable:
        return
    if not p or p.get("update_type") == "P":
        return
    t = _ts(p.get("timestamp")) or now
    if not s["pos"] or t > s["pos"]["t"]:
        s["pos"] = {"t": t, "lat": p["latitude"], "lon": p["longitude"], "alt": (p.get("altitude") or 0) * 100,
                    "gs": p.get("groundspeed"), "track": p.get("heading"), "src": "flightaware"}
        s["track"].append([t, p["latitude"], p["longitude"], s["pos"]["alt"], s["pos"]["gs"]])


def _refresh_info(s, now):
    s["info_at"] = now
    try:
        d = aeroapi.get(f"/flights/{s['ident']}", "flights")
    except aeroapi.Unavailable:
        return
    f = next((x for x in (d or {}).get("flights", []) if x.get("fa_flight_id") == s["flight"]["fa_id"]), None)
    if f:
        rec = _record(f)
        for k in ("origin", "dest"):
            rec[k].update({kk: s["flight"][k][kk] for kk in ("lat", "lon") if kk in s["flight"][k]})
        if s["flight"].get("on_src") == "adsb":
            rec["on"], rec["on_src"] = s["flight"]["on"], "adsb"
        s["flight"] = rec


def _dest_km(s, p):
    d = s["flight"]["dest"]
    return km([p["lat"], p["lon"]], [d["lat"], d["lon"]]) if p and "lat" in d else None


def _due_info(s, now):
    f, p = s["flight"], s.get("pos")
    flying = bool(f["off"]) and not f["on"]
    dep, eta = f["est_out"] or f["sched_out"], f["est_on"] or f["sched_on"]
    fresh = p and now - p["t"] < 300
    if not f["off"]:
        if dep and now > dep - EDGE_DEP_S:
            if fresh and not p.get("ground") and p.get("alt"):
                return SEEN_INFO_EVERY_S       # airborne on ADS-B before FlightAware has a take-off time
            return EDGE_INFO_EVERY_S
        return 3600
    if flying:
        near = _dest_km(s, p) if fresh else None
        if near is not None and near < NEAR_DEST_KM and (p.get("ground") or (p.get("alt") or 0) < LOW_FT):
            return SEEN_INFO_EVERY_S
        if eta and now > eta - EDGE_ARR_S:
            return EDGE_INFO_EVERY_S
        return INFO_EVERY_S
    return 3600


def taxiing_in(s, now):
    on = s["flight"].get("on")
    return bool(on) and now - on < TAXI_FOLLOW_S and now - max(on, s.get("moving_at") or 0) < PARKED_S


def _poll_every(s, now):
    p = s.get("pos")
    if p and now - p["t"] < 300 and ((p.get("ground") and (p.get("gs") or 0) >= 5)
                                     or (not p.get("ground") and (p.get("alt") or 0) < LOW_FT)):
        return LOW_POLL_S
    return POLL_S


def _refresh():
    try:
        with _lock:
            s = json.loads(json.dumps(_load()))
        if not s.get("ident"):
            return
        now = time.time()
        s["tick_at"] = now
        f = s["flight"]
        flying = bool(f["off"]) and not f["on"]
        if not f["on"] and now - s["info_at"] >= _due_info(s, now):
            _refresh_info(s, now)
            if flying and not s.get("fixes"):
                _fetch_route(s)
        if taxiing_in(s, now) or not f["on"] and (flying or (f["sched_out"] and now > f["sched_out"] - 1800)):
            _poll_free(s, now)
            if s["flight"]["off"] and not s["flight"]["on"] and (not s["pos"] or now - s["pos"]["t"] > STALE_S) \
                    and now - s["fa_pos_at"] >= FA_POSITION_EVERY_S:
                _poll_fa_position(s, now)
        with _lock:
            if _load().get("ident") == s["ident"]:      # not stopped or replaced meanwhile
                _save(s)
    except Exception as e:
        print(f"flight: refresh failed ({type(e).__name__}: {e})", flush=True)
    finally:
        _busy["refresh"] = False


def current():
    """The tracked flight (starting a background refresh when one is due), or None. Hands the panel back LANDED_SHOW_S
    after landing."""
    with _lock:
        s = _load()
        if not s.get("ident"):
            return None
        f = s["flight"]
        done = f.get("on") and time.time() - f["on"] > LANDED_SHOW_S
    if done:
        stop()
        return None
    now = time.time()
    if not _busy["refresh"] and (not f.get("on") or taxiing_in(s, now)) and now - s.get("tick_at", 0) >= _poll_every(s, now):
        _busy["refresh"] = True
        threading.Thread(target=_refresh, daemon=True).start()
    return json.loads(json.dumps(s))


def summary():
    s = _load()
    if not s.get("ident"):
        return {"tracking": None, "key": aeroapi.available()}
    f = s["flight"]
    return {"tracking": s["ident"], "route": f"{f['origin']['iata']}-{f['dest']['iata']}", "status": f["status"],
            "key": True, "usage": aeroapi.usage()}


# ---- geometry for the globe ------------------------------------------------------------------------------------------
def km(a, b):
    return adsb.km(a, b)


def _gc_split(a, b, step=PATH_STEP_DEG):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    v1 = (math.cos(la1) * math.cos(lo1), math.cos(la1) * math.sin(lo1), math.sin(la1))
    v2 = (math.cos(la2) * math.cos(lo2), math.cos(la2) * math.sin(lo2), math.sin(la2))
    om = math.acos(max(-1.0, min(1.0, sum(x * y for x, y in zip(v1, v2)))))
    n = max(1, math.ceil(math.degrees(om) / step))
    out = []
    for i in range(n):
        t = i / n
        if om < 1e-9:
            v = v1
        else:
            k1, k2 = math.sin((1 - t) * om) / math.sin(om), math.sin(t * om) / math.sin(om)
            v = [k1 * x + k2 * y for x, y in zip(v1, v2)]
        out.append([round(math.degrees(math.asin(max(-1, min(1, v[2])))), 2), round(math.degrees(math.atan2(v[1], v[0])), 2)])
    return out


def densify(points, limit=PATH_MAX):
    """A path with long legs split to follow the globe, thinned evenly to the panel's limit (the ends always kept)."""
    if len(points) < 2:
        return [list(p) for p in points]
    out = []
    for a, b in zip(points, points[1:]):
        out += _gc_split(a, b)
    out.append([round(points[-1][0], 2), round(points[-1][1], 2)])
    if len(out) > limit:
        step = (len(out) - 1) / (limit - 1)
        out = [out[round(i * step)] for i in range(limit)]
    return out


def ahead(s):
    """The filed route still to fly: from the plane (or the origin) through the fixes after the nearest, to the
    destination. [] without a filed route."""
    fixes = s.get("fixes") or []
    if not fixes:
        return []
    f = s["flight"]
    here = [s["pos"]["lat"], s["pos"]["lon"]] if s.get("pos") else ([f["origin"]["lat"], f["origin"]["lon"]] if "lat" in f["origin"] else fixes[0])
    i = min(range(len(fixes)), key=lambda k: km(here, fixes[k]))
    if "lat" in f["dest"] and i + 1 < len(fixes):
        dest = [f["dest"]["lat"], f["dest"]["lon"]]
        if km(here, dest) < km(fixes[i], dest):
            i += 1
    return [here] + fixes[i:] + ([[f["dest"]["lat"], f["dest"]["lon"]]] if "lat" in f["dest"] else [])
