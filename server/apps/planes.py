"""Flight radar: the plane you can look up and see, or a map of what is around when there is none.

A card about the plane: airline logo, flight, route in big letters, type and distance, height and speed, where to look,
and a strip of sky with its silhouette flying where it is. Otherwise the aircraft around home on a map, north up, moving
between updates, with the nearest major airport marked.

Which plane gets a card: until you say what you can see (the app's settings), one flying more or less overhead. With your
window set (which way it looks and how high), a plane inside it, the strip is the view out of it, and the map shows it.

Positions come from the free ADS-B feeds over the internet (server/adsb.py), so no antenna is needed. Routes come from FlightAware, with your key
(radar_routes.py); airports from Natural Earth. Distances follow the units setting.
"""
import math
import pathlib
import sys
import threading

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import adsb  # noqa: E402
import config  # noqa: E402
import mapdata  # noqa: E402
import radar_routes  # noqa: E402
import scene as sb  # noqa: E402
from planecard import (AMBER, DIM, DOT, FAINT, NM_KM, POINTS, RIGHT, W, WHITE, WINDOW_KM, _rect, _text, _units,  # noqa: E402
                       card_scene, elevation, in_view, radius_km, window)

CX, CY, R = 96, 32, 30                 # the radar map: centre and radius
STICK_DEG = 8                          # the plane on the card is kept until another is this much higher
AIRPORT_MAX_KM = 40                    # a major airport this close is brought onto the map

SETTINGS = {"planes": [{
    "title": "What you can see",
    "note": "Say which way your window looks and the card shows planes you can see from it, flying across that view. "
            "Leave both directions unset to get a card only for planes passing overhead. The radius is how far the radar "
            "looks, in miles (km if you use metric); leave it on auto to let the radar choose. A plane within the focus radius always gets a card; on auto, "
            "that is one high overhead.",
    "section": "planes",
    "fields": [{"name": "radius", "label": "Radius", "type": "number", "min": 1, "max": 100, "default": "auto"},
               {"name": "focus", "label": "Focus radius", "type": "number", "min": 1, "max": 100, "default": "auto"},
               {"name": "from", "label": "Left edge of the view (direction)", "type": "choice", "choices": list(POINTS)},
               {"name": "to", "label": "Right edge of the view (direction)", "type": "choice", "choices": list(POINTS)},
               {"name": "min_up", "label": "Lowest you can see (degrees up)", "type": "number", "min": 0, "max": 80, "default": 5},
               {"name": "max_up", "label": "Highest you can see (degrees up)", "type": "number", "min": 10, "max": 90, "default": 60}],
}, {
    "title": "Routes need a FlightAware key",
    "note": "Where a plane is flying from and to comes from FlightAware AeroAPI (the same key "
            "as the flight tracker's). Without a key the card shows everything but the route. Each plane looked up costs about "
            "half a cent; calls stop at $5 a month.",
    "section": "planes",
    "keys": {"aeroapi_key": "AeroAPI key"},
    "fields": [{"name": "routes_per_day", "label": "Most lookups in a day", "type": "number", "min": 0, "max": 200, "default": radar_routes.PER_DAY}],
}]}


_picked = {"hex": None}
_airports = {"list": None, "loading": False}


def _load_airports():
    try:
        feats = mapdata._source("ne_10m_airports")["features"]
        _airports["list"] = [(f["properties"].get("iata_code"), f["geometry"]["coordinates"][1], f["geometry"]["coordinates"][0])
                             for f in feats if "major" in (f["properties"].get("type") or "") and f["properties"].get("iata_code")]
    except Exception:
        pass
    finally:
        _airports["loading"] = False


def nearest_airport(lat, lon):
    """(code, distance km, bearing degrees) of the nearest major airport within AIRPORT_MAX_KM, or None (also while the
    list is being fetched, the first time)."""
    if _airports["list"] is None:
        if not _airports["loading"]:
            _airports["loading"] = True
            threading.Thread(target=_load_airports, daemon=True, name="airports").start()
        return None
    best = None
    for code, a, b in _airports["list"]:
        if abs(a - lat) > 1:
            continue
        brg, nm = adsb.bearing_distance(lat, lon, a, b)
        if nm * NM_KM <= AIRPORT_MAX_KM and (not best or nm * NM_KM < best[1]):
            best = (code, nm * NM_KM, brg)
    return best


def pick(planes, view):
    """The plane to show a card for: the highest in the sky of those in view, not swapping for one barely higher."""
    seen = [p for p in planes if in_view(p, view)]
    if not seen:
        _picked["hex"] = None
        return None
    best = max(seen, key=elevation)
    held = next((p for p in seen if p["hex"] == _picked["hex"]), None)
    if held and elevation(best) - elevation(held) < STICK_DEG:
        best = held
    _picked["hex"] = best["hex"]
    return best


def radar_scene(planes, airport, range_km, view=None):
    scale = R / range_km
    air = sum(not p["ground"] for p in planes)
    nodes = [_text("title", 2, 2, "FLIGHTS", DIM, w=60), _text("count", 2, 10, f"{air} nearby", WHITE, w=60)]
    edge = lambda brg, r: (round(CX + r * math.sin(math.radians(brg))), round(CY - r * math.cos(math.radians(brg))))
    if view:                                           # what you can see: two edges and an arc, as far as planes are picked
        start, width = view[0], view[1]
        reach = min(R, (radius_km() or WINDOW_KM) * scale)
        arc = [edge(start + width * k / 8, reach) for k in range(9)]
        sides = [] if width >= 360 else [((CX, CY), edge(start, R)), ((CX, CY), edge(start + width, R))]
        for i, (a, b) in enumerate(sides + list(zip(arc, arc[1:]))):
            nodes.append({"id": f"sight{i}", "type": "line", "x": a[0], "y": a[1], "x2": b[0], "y2": b[1], "color": FAINT})
    at = lambda brg, km: (CX + km * math.sin(math.radians(brg)) * scale, CY - km * math.cos(math.radians(brg)) * scale)
    if airport:
        code, km, brg = airport
        x, y = at(brg, km)
        nodes.append(_rect("airport", round(x) - 1, round(y) - 1, 2, 2, WHITE))
        width = sb.text_width("tiny", code)
        beside = round(x) + 3 if round(x) + 3 + width <= RIGHT else round(x) - 3 - width      # right of the dot, else left
        nodes.append(_text("airport.code", beside, max(2, min(57, round(y) - 3)), code, DIM, font="tiny"))
    for i, p in enumerate(planes):
        km = p["dst"] * NM_KM
        if km > range_km or p["ground"]:
            continue
        x, y = at(p["brg"], km)
        node = _rect(f"ac{i}", int(x), int(y), 1, 1, DOT)
        node["xf"], node["yf"] = round(x - int(x), 3), round(y - int(y), 3)
        if p.get("track") is not None and p.get("gs"):                        # it keeps moving on the panel between updates
            v = p["gs"] * NM_KM / 3600 * scale
            node["vx_px_s"] = round(v * math.sin(math.radians(p["track"])), 3)
            node["vy_px_s"] = round(-v * math.cos(math.radians(p["track"])), 3)
        nodes.append(node)
    nodes.append(_rect("me", CX - 1, CY - 1, 2, 2, WHITE))
    return {"v": 1, "bg": "#000000", "nodes": nodes}


def radar():
    lat, lon = config.home()
    view = window()
    airport = nearest_airport(lat, lon)
    range_km = max(_units()[0], airport[1] * 1.15) if airport else _units()[0]
    if view:
        range_km = max(range_km, WINDOW_KM)
    radius = radius_km()
    if radius:                                         # a set radius is the map's range, and nothing beyond it counts
        range_km = radius
        airport = airport if airport and airport[1] <= radius else None
    try:
        planes = adsb.around(lat, lon, math.ceil(range_km / NM_KM) + 1)
    except adsb.Unavailable as e:
        return sb.message_scene("FLIGHT RADAR", f"No flight data right now ({e})")
    if radius:
        planes = [p for p in planes if p["dst"] * NM_KM <= radius]
    best = pick(planes, view)
    if best:
        route, note = radar_routes.lookup(best["callsign"])
        # a plane there for being close may be outside the window: then the card's strip shows the whole horizon
        inside = view and (best["brg"] - view[0]) % 360 <= view[1] and view[2] <= elevation(best) <= view[3]
        return card_scene(best, route, planes, view if inside else None, note)
    return radar_scene(planes, airport, range_km, view)


TTL = {"planes": 5}
APPS = {"planes": radar}
TITLES = {"planes": "flight radar"}
STATUS = {"Flight data": lambda: [{"label": n, "state": "warn" if s["error"] else "good",
                                   "text": s["error"] or "ok"} for n, s in adsb.status().items()]}
