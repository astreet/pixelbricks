"""Flight radar: the plane you could look up and see, or a radar of what is around when there is none.

With a plane in sight, a card about it: flight and airline, the route in big letters, type and distance, height and speed,
where to look, and a compass ruler showing its bearing among the others. Otherwise the aircraft around home on a map,
north up, moving between updates, with the nearest major airport marked.

Positions come from the free ADS-B feeds over the internet (server/adsb.py), so no antenna is needed: what you see is
whatever the volunteer receivers near you hear. Routes come from adsbdb when it knows the callsign; airports from
Natural Earth. Distances follow the units setting.
"""
import math
import pathlib
import sys
import threading

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import adsb  # noqa: E402
import config  # noqa: E402
import mapdata  # noqa: E402
import scene as sb  # noqa: E402

AMBER, WHITE, DIM, LOOK = "#ff9600", "#e6e6e6", "#8c6400", "#ffdc00"
DOT, FAINT, RING = "#ffb44a", "#8a5200", "#3c2400"
W, RIGHT = 128, 127                    # RIGHT: a right-aligned box ends here, its ink 2 px from the edge
CX, CY, R = 96, 32, 30                 # the radar map: centre and radius
NM_KM, FT_M = 1.852, 0.3048
SIGHT_DEG = 10                         # lower than this above the horizon, buildings and haze usually hide it
STICK_DEG = 8                          # the plane on the card is kept until another is this much higher
AIRPORT_MAX_KM = 40                    # a major airport this close is brought onto the map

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


def pick(planes, look_km):
    """The plane to show a card for: the highest in the sky of those in sight, not swapping for one barely higher."""
    seen = [p for p in planes if not p["ground"] and p["dst"] * NM_KM <= look_km and elevation(p) >= SIGHT_DEG]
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
    return ("N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW")[int((brg % 360) / 22.5 + 0.5) % 16]


def _text(id_, x, y, text, color, w=0, font="small", align="left"):
    w = w or sb.text_width(font, text)
    n = {"id": id_, "type": "text", "x": x, "y": y, "w": w, "font": font, "text": text, "color": color}
    if align != "left":
        n["align"] = align
    if sb.text_width(font, text) > w:
        n.pop("align", None)
        n.update(overflow="scroll", mode="bounce", speed_px_s=12, pause_ms=1500)
    return n


def _rect(id_, x, y, w, h, fill):
    return {"id": id_, "type": "rect", "x": x, "y": y, "w": w, "h": h, "fill": fill}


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


def card_scene(p, route, others):
    _, per_unit, unit = _units()
    callsign = (route or {}).get("flight") or p["callsign"]
    nodes = [_text("callsign", 2, 2, callsign, AMBER, w=54)]
    if route and route.get("airline"):
        nodes.append(_text("airline", 58, 2, route["airline"], DIM, w=RIGHT - 58, align="right"))
    if route:
        nodes += _route(route["origin"]["iata"], route["dest"]["iata"], 2, 10)
    else:
        nodes.append(_text("type.big", 2, 10, p["type"] or p["callsign"], WHITE, w=124, font="medium"))
    nodes.append(_text("type", 2, 26, (p["type"] if route else "route unknown") or "", DIM, w=80))
    nodes.append(_text("dist", RIGHT - 44, 26, f"{p['dst'] * NM_KM / per_unit:.1f}{unit}", DIM, w=44, align="right"))
    rate = p.get("rate") or 0
    arrow = "\x19" if rate < -300 else "\x18" if rate > 300 else "="          # the font's down and up arrows
    stats = [f"{25 * round(p['alt'] / 25):,}ft"] if p.get("alt") is not None else []
    if p.get("gs") is not None:
        stats.append(f"{5 * round(p['gs'] / 5)}kt{arrow}")
    nodes.append(_text("stats", 2, 35, " ".join(stats), AMBER, w=124))
    nodes.append(_text("look", 2, 44, f"Look {_compass(p['brg'])}, {round(elevation(p))} deg up", LOOK, w=124))
    # the compass ruler: north at both ends, this plane's bearing marked, the others as dots
    column = lambda brg: 2 + round((brg % 360) / 360 * 123)
    nodes.append(_rect("ruler", 2, 56, 124, 1, RING))
    for i, (deg, name) in enumerate(((0, "N"), (90, "E"), (180, "S"), (270, "W"), (360, "N"))):
        x = 2 + round(deg / 360 * 123)
        nodes.append(_rect(f"tick{i}", x, 57, 1, 1, RING))
        nodes.append(_text(f"point{i}", max(2, min(RIGHT - 4, x - 1)), 58, name, DIM, font="tiny"))
    for i, o in enumerate(o for o in others if o["hex"] != p["hex"] and not o["ground"]):
        nodes.append(_rect(f"other{i}", min(124, column(o["brg"])), 53, 2, 2, FAINT))
    x = column(p["brg"])
    for row, half in enumerate((3, 2, 1, 0)):                                # a triangle pointing down at the ruler
        nodes.append(_rect(f"mark{row}", max(0, x - half), 52 + row, min(W, x + half + 1) - max(0, x - half), 1, DOT))
    return {"v": 1, "bg": "#000000", "nodes": nodes}


def radar_scene(planes, airport, range_km):
    _, per_unit, unit = _units()
    scale = R / range_km
    air = sum(not p["ground"] for p in planes)
    nodes = [_text("title", 2, 2, "FLIGHTS", DIM, w=60),
             _text("count", 2, 12, f"{air} nearby" if air else "none up", WHITE, w=60),
             _text("range", 2, 57, f"{round(range_km / per_unit)} {unit} out", DIM, font="tiny")]
    points = [(CX + R * math.sin(math.radians(a)), CY - R * math.cos(math.radians(a))) for a in range(0, 361, 15)]
    nodes += [{"id": f"ring{i}", "type": "line", "x": round(a[0]), "y": round(a[1]), "x2": round(b[0]), "y2": round(b[1]),
               "color": RING} for i, (a, b) in enumerate(zip(points, points[1:]))]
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
    look_km = _units()[0]
    airport = nearest_airport(lat, lon)
    range_km = max(look_km, airport[1] * 1.15) if airport else look_km
    try:
        planes = adsb.around(lat, lon, math.ceil(range_km / NM_KM) + 1)
    except adsb.Unavailable as e:
        return sb.message_scene("FLIGHT RADAR", f"No flight data right now ({e})")
    best = pick(planes, look_km)
    if best:
        return card_scene(best, adsb.route(best), planes)
    return radar_scene(planes, airport, range_km)


TTL = {"planes": 5}
APPS = {"planes": radar}
TITLES = {"planes": "flight radar"}
STATUS = {"Flight data": lambda: [{"label": n, "state": "warn" if s["error"] else "good",
                                   "text": s["error"] or "ok"} for n, s in adsb.status().items()]}
