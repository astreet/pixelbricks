"""Flight radar: the plane you can look up and see, or a map of what is around when there is none.

A card about the plane: airline logo, flight, route in big letters, type and distance, height and speed, where to look,
and a strip of sky with its silhouette flying where it is. Otherwise the aircraft around home on a map, north up, moving
between updates, with the major airports nearby marked.

Which plane gets a card: until you say what you can see (the app's settings), one flying more or less overhead. With your
window set (which way it looks and how high), a plane inside it, the strip is the view out of it, and the map shows it.

Positions come from the free ADS-B feeds over the internet (server/adsb.py), so no antenna is needed. Routes come from FlightAware, with your key
(radar_routes.py); airports from Natural Earth. Distances follow the units setting.
"""
import hashlib
import json
import math
import pathlib
import sys
import threading
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import adsb  # noqa: E402
import config  # noqa: E402
import lwi  # noqa: E402
import weather  # noqa: E402
from PIL import Image  # noqa: E402
import mapdata  # noqa: E402
import radar_routes  # noqa: E402
import scene as sb  # noqa: E402
from planecard import (AMBER, DIM, DOT, FAINT, NM_KM, POINTS, RIGHT, W, WHITE, WINDOW_KM, _rect, _text, _units,  # noqa: E402
                       card_scene, elevation, in_view, radius_km, window)

R = 30                                 # pixels the range covers on the radar map, from home
SEA_DIM, SHORE_DIM = (0, 22, 64), (40, 40, 40)   # the geography behind the idle radar
STICK_DEG = 8                          # the plane on the card is kept until another is this much higher
AIRPORT_MAX_KM = 40                    # major airports this close are all brought onto the map

SETTINGS = {"planes": [{
    "title": "What you can see",
    "note": "Say which way your window looks and the card shows planes you can see from it, flying across that view. "
            "The radius is how far the radar looks, in miles (km if you use metric); leave it on auto to let the radar "
            "choose. The focus radius counts only with both directions unset: a plane that close gets a card (on auto, only "
            "one passing high overhead). While no plane is close, the map is centred between home and the major airports "
            "nearby; you can add one by its code (LCY) and move the map (miles, or km).",
    "section": "planes",
    "fields": [{"name": "radius", "label": "Radius", "type": "number", "min": 1, "max": 100, "default": "auto"},
               {"name": "focus", "label": "Focus radius", "type": "number", "min": 1, "max": 100, "default": "auto"},
               {"name": "airport", "label": "Also show airport", "type": "text", "max": 4, "default": "e.g. LCY"},
               {"name": "shift_east", "label": "Move map east", "type": "number", "min": -100, "max": 100, "default": 0},
               {"name": "shift_north", "label": "Move map north", "type": "number", "min": -100, "max": 100, "default": 0},
               {"name": "map", "label": "Map behind the radar", "type": "choice", "choices": ["on", "off"]},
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
adsb_prefix = {}                       # IATA code -> the first two letters of its ICAO code
PLACES = config.state_file("radar_airports.json")   # where typed airports are, once looked up: airports don't move
_places = {}                           # code -> [lat, lon]
FRAME_WAIT_S = 20                      # the longest the map is held back for the airports that frame it
_waiting = {"for": None, "since": 0.0}


def _place(code, lat, lon):
    """[lat, lon] of an airport typed into the settings (home is at lat, lon), or None (unknown, or still being looked
    up). Looked up once and then kept on disk."""
    if code not in _places:
        try:
            _places.update(json.loads(PLACES.read_text()))
        except (OSError, ValueError):
            pass
    if code in _places:
        return _places[code]
    if len(code) == 4:
        found = adsb.airport(code)
    else:
        found = next(({"lat": a, "lon": b} for c, a, b in _airports["list"] if c == code), None)
        if not found:                      # a smaller airport: look among the codes used around the nearest major ones
            near = sorted(_airports["list"], key=lambda r: adsb.bearing_distance(lat, lon, r[1], r[2])[1])[:6]
            prefixes = dict.fromkeys(adsb_prefix[c] for c, _, _ in near if c in adsb_prefix)
            found = adsb.airport_by_iata(code, list(prefixes)) or (config.units()["distance"] == "mi" and adsb.airport("K" + code)) or None
    if not found:
        return None
    _places[code] = [found["lat"], found["lon"]]
    try:
        PLACES.parent.mkdir(parents=True, exist_ok=True)
        PLACES.write_text(json.dumps(_places))
    except OSError:
        pass
    return _places[code]


def named_airport(lat, lon):
    """(code, distance km, bearing degrees) of the airport typed into the settings, or None (none, unknown, or still
    being looked up)."""
    code = str(config.section("planes").get("airport") or "").upper()
    if len(code) not in (3, 4) or _airports["list"] is None:
        return None
    at = _place(code, lat, lon)
    if not at:
        return None
    brg, nm = adsb.bearing_distance(lat, lon, *at)
    return code, nm * NM_KM, brg


def airports_near(lat, lon, within_km):
    """[(code, distance km, bearing degrees)] of the major airports within within_km, nearest first, and the one named
    in the settings wherever it is. [] while the list is being fetched, the first time."""
    if _airports["list"] is None:
        if not _airports["loading"]:
            _airports["loading"] = True
            threading.Thread(target=_load_airports, daemon=True, name="airports").start()
        return []
    found = []
    for code, a, b in _airports["list"]:
        if abs(a - lat) > 1:
            continue
        brg, nm = adsb.bearing_distance(lat, lon, a, b)
        if nm * NM_KM <= within_km:
            found.append((code, nm * NM_KM, brg))
    named = named_airport(lat, lon)
    if named and named[0] not in [a[0] for a in found]:
        found.append(named)
    return sorted(found, key=lambda a: a[1])


def framing_pending():
    """Whether an airport that frames the map is still being looked up: the radar says Loading rather than draw a map
    that then jumps. Call after airports_near (which starts the lookups). Never for longer than FRAME_WAIT_S."""
    code = str(config.section("planes").get("airport") or "").upper()
    if _airports["list"] is not None and not (len(code) in (3, 4) and code not in _places and adsb.looking_up("airports")):
        return False
    what = (config.home(), code)
    if _waiting["for"] != what:
        _waiting.update({"for": what, "since": time.time()})
    return time.time() - _waiting["since"] < FRAME_WAIT_S


def loading_scene():
    return {"v": 1, "bg": "#000000", "nodes": [_text("title", 2, 2, "FLIGHTS", DIM, w=60), _text("msg", 2, 10, "Loading", WHITE, w=60)]}


def _shift_km(name):
    """The map shift typed into the settings (miles or km, whichever is in use; negative goes the other way), in km."""
    try:
        return float(config.section("planes").get(name) or 0) * _units()[1]
    except (TypeError, ValueError):
        return 0


def frame(airports, range_km):
    """(km a pixel, x, y of home) on the idle radar: the middle of the panel is midway between home and the airports
    (the middle of the box around them all), zoomed out from range_km if they don't all fit, then shifted as set."""
    at = [(0, 0)] + [(km * math.sin(math.radians(brg)), -km * math.cos(math.radians(brg))) for _, km, brg in airports]
    xs, ys = [p[0] for p in at], [p[1] for p in at]                # km east and south of home
    scale = min(R / range_km, 115 / max(max(xs) - min(xs), 1e-6), 55 / max(max(ys) - min(ys), 1e-6))
    east = (min(xs) + max(xs)) / 2 + _shift_km("shift_east")
    south = (min(ys) + max(ys)) / 2 - _shift_km("shift_north")
    return 1 / scale, round(W / 2 - east * scale), round(32 - south * scale)


def _load_airports():
    try:
        feats = mapdata._source("ne_10m_airports")["features"]
        adsb_prefix.update({f["properties"]["iata_code"]: f["properties"]["gps_code"][:2] for f in feats
                            if f["properties"].get("iata_code") and len(f["properties"].get("gps_code") or "") == 4})
        _airports["list"] = [(f["properties"].get("iata_code"), f["geometry"]["coordinates"][1], f["geometry"]["coordinates"][0])
                             for f in feats if "major" in (f["properties"].get("type") or "") and f["properties"].get("iata_code")]
    except Exception:
        pass
    finally:
        _airports["loading"] = False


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


def _backdrop(km, cx, cy):
    """The weather map's geography (weather.draw_map), dim, at the radar's own centre and scale (km a pixel, home at cx, cy), as an image node; None
    until that map has been built for home. Drawn once for each home and range."""
    water, rivers = mapdata.path("water"), mapdata.path("rivers")
    if water is None or config.section("planes").get("map") == "off":
        return None
    name = hashlib.sha1(f"{config.home()} {km:.4f} {cx} {cy} {water.stat().st_mtime} {rivers and rivers.stat().st_mtime} {weather.MAP_REV}".encode()).hexdigest()[:10]
    f = lwi.DIR / "planes" / f"map-{name}.lwi"
    if not f.exists():
        out = Image.new("RGB", (W, 64), (0, 0, 0))
        weather.draw_map(out, SEA_DIM, SHORE_DIM, SEA_DIM, km=km, cx=cx, cy=cy)
        f.parent.mkdir(parents=True, exist_ok=True)
        for old in f.parent.glob("map-*.lwi"):
            old.unlink(missing_ok=True)
        f.write_bytes(weather.lwi(out))
    return {"id": "geo", "type": "image", "x": 0, "y": 0, "w": W, "h": 64, "asset": f"planes/map-{name}",
            "hash": hashlib.sha1(f.read_bytes()).hexdigest()[:8]}


def radar_scene(planes, airports, range_km, view=None, reach_km=None):
    km_px, cx, cy = frame(airports, range_km)
    scale, reach_km = 1 / km_px, reach_km or range_km
    air = sum(not p["ground"] and p["dst"] * NM_KM <= range_km for p in planes)
    nodes = [_text("title", 2, 2, "FLIGHTS", DIM, w=60), _text("count", 2, 10, f"{air} nearby", WHITE, w=60)]
    edge = lambda brg, r: (round(cx + r * math.sin(math.radians(brg))), round(cy - r * math.cos(math.radians(brg))))
    if view:                                           # what you can see: two edges and an arc, as far as planes are picked
        start, width = view[0], view[1]
        reach = min(R, (radius_km() or WINDOW_KM) * scale)
        arc = [edge(start + width * k / 8, reach) for k in range(9)]
        sides = [] if width >= 360 else [((cx, cy), edge(start, R)), ((cx, cy), edge(start + width, R))]
        for i, (a, b) in enumerate(sides + list(zip(arc, arc[1:]))):
            nodes.append({"id": f"sight{i}", "type": "line", "x": a[0], "y": a[1], "x2": b[0], "y2": b[1], "color": FAINT})
    at = lambda brg, km: (cx + km * math.sin(math.radians(brg)) * scale, cy - km * math.cos(math.radians(brg)) * scale)
    for n, (code, km, brg) in enumerate(airports):
        x, y = at(brg, km)
        tag = f"airport{n or ''}"
        nodes.append(_rect(tag, round(x) - 1, round(y) - 1, 2, 2, WHITE))
        width = sb.text_width("tiny", code)
        beside = round(x) + 3 if round(x) + 3 + width <= RIGHT else round(x) - 3 - width      # right of the dot, else left
        nodes.append(_text(f"{tag}.code", beside, max(2, min(57, round(y) - 3)), code, DIM, font="tiny"))
    for i, p in enumerate(planes):
        km = p["dst"] * NM_KM
        if km > reach_km or p["ground"]:
            continue
        x, y = at(p["brg"], km)
        if not (0 <= x < W and 0 <= y < 64):
            continue
        node = _rect(f"ac{i}", int(x), int(y), 1, 1, DOT)
        node["xf"], node["yf"] = round(x - int(x), 3), round(y - int(y), 3)
        if p.get("track") is not None and p.get("gs"):                        # it keeps moving on the panel between updates
            v = p["gs"] * NM_KM / 3600 * scale
            node["vx_px_s"] = round(v * math.sin(math.radians(p["track"])), 3)
            node["vy_px_s"] = round(-v * math.cos(math.radians(p["track"])), 3)
        nodes.append(node)
    nodes.append(_rect("me", cx - 1, cy - 1, 2, 2, WHITE))
    geo = _backdrop(km_px, cx, cy)
    return {"v": 1, "bg": "#000000", "nodes": ([geo] if geo else []) + nodes}


def radar():
    lat, lon = config.home()
    view = window()
    radius = radius_km()                  # a set radius is the map's range, and nothing beyond it counts
    range_km = radius or max(_units()[0], WINDOW_KM if view else 0)
    airports = airports_near(lat, lon, min(AIRPORT_MAX_KM, radius or AIRPORT_MAX_KM))
    km_px, cx, cy = frame(airports, range_km)
    # planes are drawn out to the furthest corner of the panel, so the map isn't empty away from home
    focus = None if view else radius_km("focus")           # and as far as a plane can be that gets a card
    reach = radius or max(range_km, km_px * math.hypot(max(cx, W - cx), max(cy, 64 - cy)), focus or 0)
    try:
        planes = adsb.around(lat, lon, math.ceil(reach / NM_KM) + 1)
    except adsb.Unavailable as e:
        return sb.message_scene("FLIGHT RADAR", f"No flight data right now ({e})")
    if radius:
        planes = [p for p in planes if p["dst"] * NM_KM <= radius]
    best = pick(planes, view)
    if best:
        route, note = radar_routes.lookup(best["callsign"])
        return card_scene(best, route, planes, view, note)
    if framing_pending():
        return loading_scene()
    return radar_scene(planes, airports, range_km, view, reach)


TTL = {"planes": 5}
APPS = {"planes": radar}
TITLES = {"planes": "flight radar"}
STATUS = {"Flight data": lambda: [{"label": n, "state": "warn" if s["error"] else "good",
                                   "text": s["error"] or "ok"} for n, s in adsb.status().items()]}
