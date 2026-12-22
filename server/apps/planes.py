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
import airline_logos  # noqa: E402
import config  # noqa: E402
import mapdata  # noqa: E402
import planeart  # noqa: E402
import radar_routes  # noqa: E402
import scene as sb  # noqa: E402

AMBER, WHITE, DIM, LOOK = "#ff9600", "#e6e6e6", "#6e4100", "#ffdc00"
DOT, FAINT = "#ffb44a", "#8a5200"
W, RIGHT = 128, 127                    # RIGHT: a right-aligned box ends here, its ink 2 px from the edge
CX, CY, R = 96, 32, 30                 # the radar map: centre and radius
STRIP_TOP, STRIP_BOTTOM = 53, 63       # rows of the card's strip of sky
LOGO = 31
NM_KM, FT_M = 1.852, 0.3048
OVERHEAD_DEG = 45                      # with no window set: this high up counts as flying overhead
WINDOW_KM = 30                         # with a window set: further off than this is too small to see
STICK_DEG = 8                          # the plane on the card is kept until another is this much higher
AIRPORT_MAX_KM = 40                    # a major airport this close is brought onto the map
POINTS = ("N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW")

SETTINGS = {"planes": [{
    "title": "What you can see",
    "note": "Say which way your window looks and the card shows planes you can see from it, flying across that view. "
            "Leave both directions unset to get a card only for planes passing overhead.",
    "section": "planes",
    "fields": [{"name": "from", "label": "Left edge of the view (direction)", "type": "choice", "choices": list(POINTS)},
               {"name": "to", "label": "Right edge of the view (direction)", "type": "choice", "choices": list(POINTS)},
               {"name": "min_up", "label": "Lowest you can see (degrees up)", "type": "number", "min": 0, "max": 80, "default": 5},
               {"name": "max_up", "label": "Highest you can see (degrees up)", "type": "number", "min": 10, "max": 90, "default": 60}],
}, {
    "title": "Routes need a FlightAware key",
    "note": "Where a plane is flying from and to comes from FlightAware AeroAPI (flightaware.com/aeroapi/portal; the same key "
            "as the flight tracker's). Without a key the card shows everything but the route. Each plane looked up costs about "
            "half a cent; calls stop at $5 a month.",
    "section": "planes",
    "keys": {"aeroapi_key": "AeroAPI key"},
    "fields": [{"name": "routes_per_day", "label": "Most lookups in a day", "type": "number", "min": 0, "max": 200, "default": radar_routes.PER_DAY}],
}]}


def window():
    """(first bearing, width in degrees, lowest, highest elevation) of the view set in the settings, or None."""
    c = config.section("planes")
    try:
        lo, hi = POINTS.index(c["from"]) * 22.5, POINTS.index(c["to"]) * 22.5
    except (KeyError, ValueError):
        return None
    low, high = float(c.get("min_up") if c.get("min_up") is not None else 5), float(c.get("max_up") or 60)
    return lo, (hi - lo) % 360 or 360, min(low, high), max(low, high)


_picked = {"hex": None}
_airports = {"list": None, "loading": False}


def _units():
    """(look range km, km per unit, unit name)."""
    return (16.1, 1.609344, "mi") if config.units()["distance"] == "mi" else (15.0, 1.0, "km")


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


def elevation(p):
    """Degrees above the horizon, about (heights are above sea level)."""
    return math.degrees(math.atan2((p.get("alt") or 0) * FT_M, max(p["dst"], 0.01) * NM_KM * 1000))


def in_view(p, view):
    """Whether aircraft p would get a card: inside the window if one is set, else overhead."""
    if p["ground"] or p.get("alt") is None:
        return False
    if view is None:
        return elevation(p) >= OVERHEAD_DEG
    start, width, low, high = view
    return (p["brg"] - start) % 360 <= width and low <= elevation(p) <= high and p["dst"] * NM_KM <= WINDOW_KM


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


def _compass(brg):
    return POINTS[int((brg % 360) / 22.5 + 0.5) % 16]


def _text(id_, x, y, text, color, w=0, font="small", align="left"):
    """Text whose first lit pixel lands on column x; too long for its box, it scrolls."""
    if align == "left" and text:
        x -= sb.left_bearing(font, text[0])
        if w:
            w += sb.left_bearing(font, text[0])
    w = w or sb.text_width(font, text)
    n = {"id": id_, "type": "text", "x": x, "y": y, "w": w, "font": font, "text": text, "color": color}
    if sb.text_width(font, text) > w:
        n.update(overflow="scroll", mode="bounce", speed_px_s=12, pause_ms=1500)
    elif align != "left":
        n["align"] = align
    return n


def _rect(id_, x, y, w, h, fill):
    return {"id": id_, "type": "rect", "x": x, "y": y, "w": w, "h": h, "fill": fill}


def _route_width(origin, dest):
    return sb.text_width("medium", origin) + 2 + 9 + 2 + sb.text_width("medium", dest)


def _route(origin, dest, x, y):
    """'SEA -> SFO' in the big font, with a drawn arrow level with the middle of the capitals."""
    mid = sb.cap_center("medium", y)
    x -= sb.left_bearing("medium", origin[0])
    ax = x + sb.text_width("medium", origin) + 2
    return [{"id": "from", "type": "text", "x": x, "y": y, "font": "medium", "text": origin, "color": WHITE},
            _rect("shaft", ax, mid - 1, 5, 3, WHITE), _rect("head1", ax + 5, mid - 3, 1, 7, WHITE),
            _rect("head2", ax + 6, mid - 2, 1, 5, WHITE), _rect("head3", ax + 7, mid - 1, 1, 3, WHITE),
            _rect("head4", ax + 8, mid, 1, 1, WHITE),
            {"id": "to", "type": "text", "x": ax + 11, "y": y, "font": "medium", "text": dest, "color": WHITE}]


def _sky_strip(p, others, view):
    """The strip at the foot of the card: the view out of the window (the whole horizon without one), bearing across and
    height up, the plane's silhouette flying the way it goes, the others as dots."""
    start, width, low, high = view or (0, 360, 0, 90)
    column = lambda brg: (brg - start) % 360 / width * (W - 1)
    base = STRIP_BOTTOM - 1
    row = lambda elev, span: base - round((min(max(elev, low), high) - low) * span / (high - low or 1))
    nodes = [{"id": "horizon", "type": "line", "x": 0, "y": STRIP_BOTTOM, "x2": W - 1, "y2": STRIP_BOTTOM, "color": DIM}]
    for i, o in enumerate(o for o in others if o["hex"] != p["hex"] and not o["ground"] and (o["brg"] - start) % 360 <= width):
        y = row(elevation(o), base - STRIP_TOP - 2)
        nodes.append(_rect(f"other{i}", max(0, min(W - 2, round(column(o["brg"])) - 1)), y - 1, 2, 2, FAINT))
    kind = planeart.kind(p)
    gw, gh = planeart.size(kind)
    exact = column(p["brg"])
    x = max(0, min(W - gw, round(exact) - gw // 2))
    y = max(STRIP_TOP, min(STRIP_BOTTOM - gh, row(elevation(p), base - STRIP_TOP) - gh // 2))
    heading_right = math.sin(math.radians((p.get("track") or 0) - p["brg"])) > 0
    glyph = planeart.nodes(kind, x, y, DOT, flip=not heading_right)
    if p.get("gs") and p.get("track") is not None and 0 < x < W - gw:      # it crosses the sky between updates
        omega = p["gs"] * NM_KM * math.sin(math.radians(p["track"] - p["brg"])) / 3600 / max(p["dst"] * NM_KM, 0.5)
        for n in glyph:
            n["vx_px_s"] = round(math.degrees(omega) * (W - 1) / width, 2)
    if view is None:                                                       # no window: say which way is which
        nodes += [_text(f"point{i}", x_, 57, name, DIM, font="tiny") for i, (x_, name) in
                  enumerate(((0, "N"), (31, "E"), (62, "S"), (94, "W"), (124, "N")))]
    return nodes + glyph


def card_scene(p, route, others, view=None, note=""):
    """route: {"origin", "dest", "flight", "airline"} (airport codes, None when not known); note says why they aren't."""
    _, per_unit, unit = _units()
    logo = airline_logos.lookup(p["callsign"])
    x0 = 2 + LOGO + 2 if logo else 2
    room = RIGHT - x0
    route = route or {}
    callsign = route.get("flight") or p["callsign"]
    airline = route.get("airline") or ""
    known = bool(route.get("origin") and route.get("dest"))
    kind = p.get("type_name") or p.get("type") or ""
    nodes = []
    if logo:
        nodes.append({"id": "logo", "type": "image", "x": 2, "y": 2, "w": LOGO, "h": LOGO, "asset": logo[0], "hash": logo[1]})
        nodes.append(_text("callsign", x0, 2, callsign, AMBER, w=room))
    else:
        nodes.append(_text("callsign", x0, 2, callsign, AMBER, w=54))
        if airline:
            nodes.append(_text("airline", 58, 2, airline, DIM, w=RIGHT - 58, align="right"))
    if known and _route_width(route["origin"], route["dest"]) <= room:
        nodes += _route(route["origin"], route["dest"], x0, 10)
        detail = kind
    elif known:                                        # codes too wide for the big font beside the logo
        nodes.append(_text("route", x0, 14, f"{route['origin']}>{route['dest']}", WHITE, w=room))
        detail = kind
    else:
        nodes.append(_text("headline", x0, 14, kind or p["callsign"], WHITE, w=room))
        detail = note
    # the distance is beside the type; without a route that row is the note's (all of it), and the distance goes below
    dist_y, dist_colour = (26, DIM) if known else (35, DIM)
    if known:
        nodes.append(_text("detail", x0, 26, detail, DIM, w=RIGHT - 38 - x0))
    elif detail:
        small = sb.text_width("small", detail) <= room
        nodes.append(_text("detail", x0, 26 if small else 27, detail, DIM, w=room, font="small" if small else "tiny"))
    nodes.append(_text("dist", RIGHT - 36, dist_y, f"{p['dst'] * NM_KM / per_unit:.1f}{unit}", dist_colour, w=36, align="right"))
    rate = p.get("rate") or 0
    arrow = "\x19" if rate < -300 else "\x18" if rate > 300 else "="          # the font's down and up arrows
    stats = [f"{25 * round(p['alt'] / 25):,}ft"] if p.get("alt") is not None else []
    if p.get("gs") is not None:
        stats.append(f"{5 * round(p['gs'] / 5)}kt{arrow}")
    nodes.append(_text("stats", 2, 35, " ".join(stats), AMBER, w=124 if known else RIGHT - 38))
    up = elevation(p)
    look = f"Overhead, {p['dst'] * NM_KM / per_unit:.1f}{unit}" if up >= 70 else f"Look {_compass(p['brg'])}, {round(up)} deg up"
    nodes.append(_text("look", 2, 44, look, LOOK, w=124))
    if up < 70 or view:
        nodes += _sky_strip(p, others, view)
    return {"v": 1, "bg": "#000000", "nodes": nodes}


def radar_scene(planes, airport, range_km, view=None):
    scale = R / range_km
    air = sum(not p["ground"] for p in planes)
    nodes = [_text("title", 2, 2, "FLIGHTS", DIM, w=60), _text("count", 2, 10, f"{air} nearby", WHITE, w=60)]
    edge = lambda brg, r: (round(CX + r * math.sin(math.radians(brg))), round(CY - r * math.cos(math.radians(brg))))
    if view:                                           # what you can see: two edges and an arc, as far as planes are picked
        start, width = view[0], view[1]
        reach = min(R, WINDOW_KM * scale)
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
        nodes.append(_text("airport.code", max(64, min(RIGHT - width, round(x) - width // 2)), min(58, round(y) + 2), code, DIM, font="tiny"))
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
    try:
        planes = adsb.around(lat, lon, math.ceil(range_km / NM_KM) + 1)
    except adsb.Unavailable as e:
        return sb.message_scene("FLIGHT RADAR", f"No flight data right now ({e})")
    best = pick(planes, view)
    if best:
        route, note = radar_routes.lookup(best["callsign"])
        return card_scene(best, route, planes, view, note)
    return radar_scene(planes, airport, range_km, view)


TTL = {"planes": 5}
APPS = {"planes": radar}
TITLES = {"planes": "flight radar"}
STATUS = {"Flight data": lambda: [{"label": n, "state": "warn" if s["error"] else "good",
                                   "text": s["error"] or "ok"} for n, s in adsb.status().items()]}
