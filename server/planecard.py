"""The flight card: one aircraft, its route and where to look for it. The flight radar shows it for a plane overhead or in
your window (set in the radar's settings), and so does the flight tracker when the flight it follows gets that close.
"""
import math

import airline_logos
import radar_routes
import config
import planeart
import scene as sb

AMBER, WHITE, DIM, LOOK = "#ff9600", "#e6e6e6", "#6e4100", "#ffdc00"
RED = "#ff2828"
DOT, FAINT = "#ffb44a", "#8a5200"
W, RIGHT = 128, 127                    # RIGHT: a right-aligned box ends here, its ink 2 px from the edge
STRIP_TOP, STRIP_BOTTOM = 53, 63       # rows of the card's strip of sky
LOGO = 31
NM_KM, FT_M = 1.852, 0.3048
OVERHEAD_DEG = 45                      # with no window set: this high up counts as flying overhead
WINDOW_KM = 30                         # with a window set: further off than this is too small to see
POINTS = ("N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW")


def window():
    """(first bearing, width in degrees, lowest, highest elevation) of the view set in the settings, or None."""
    c = config.section("planes")
    try:
        lo, hi = POINTS.index(c["from"]) * 22.5, POINTS.index(c["to"]) * 22.5
    except (KeyError, ValueError):
        return None
    low, high = float(c.get("min_up") if c.get("min_up") is not None else 5), float(c.get("max_up") or 60)
    return lo, (hi - lo) % 360 or 360, min(low, high), max(low, high)


def _units():
    """(look range km, km per unit, unit name)."""
    return (16.1, 1.609344, "mi") if config.units()["distance"] == "mi" else (15.0, 1.0, "km")


def radius_km(name="radius"):
    """A radius set for the flight radar ("radius": how far it looks; "focus": close enough for a card), in km (typed in
    miles or km, whichever is in use), or None."""
    try:
        v = float(config.section("planes").get(name) or 0)
    except (TypeError, ValueError):
        return None
    return v * _units()[1] if v > 0 else None


def elevation(p):
    """Degrees above the horizon, about (heights are above sea level)."""
    return math.degrees(math.atan2((p.get("alt") or 0) * FT_M, max(p["dst"], 0.01) * NM_KM * 1000))


def in_view(p, view):
    """Whether aircraft p would get a card: inside the window if one is set; without one, within the focus radius if
    that is set, else overhead. Nothing beyond the radius counts."""
    radius = radius_km()
    if p["ground"] or p.get("alt") is None or (radius and p["dst"] * NM_KM > radius):
        return False
    if view is None:
        focus = radius_km("focus")
        return p["dst"] * NM_KM <= focus if focus else elevation(p) >= OVERHEAD_DEG
    start, width, low, high = view
    return (p["brg"] - start) % 360 <= width and low <= elevation(p) <= high and p["dst"] * NM_KM <= (radius or WINDOW_KM)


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
    elif detail == radar_routes.NO_KEY:                # too long for the row: one red line that scrolls
        nodes.append(_text("detail", x0, 26, detail, RED, w=room))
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
    if not known:                                      # no route row to fill: space the five rows out evenly
        rows = {"callsign": 3, "airline": 3, "headline": 13, "detail": 23, "stats": 34, "dist": 34}
        for n in nodes:
            n["y"] = rows.get(n["id"], n["y"])
    if up < 70 or view:
        nodes += _sky_strip(p, others, view)
    return {"v": 1, "bg": "#000000", "nodes": nodes}
