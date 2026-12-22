"""Planes: the aircraft around home on a little radar, with the nearest one in the air described beside it.

Positions come from the free ADS-B feeds over the internet (server/adsb.py), so no antenna is needed: what you see is
whatever the volunteer receivers near you hear. Routes come from adsbdb when it knows the callsign. The range follows
the units setting: 10 miles, or 15 km.
"""
import math
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import adsb  # noqa: E402
import config  # noqa: E402
import scene as sb  # noqa: E402

AMBER, WHITE, DIM, GRID = "#ff9600", "#e6e6e6", "#6e4100", "#2a1800"
GROUND = "#4a4a4a"
CX, CY, R = 31, 32, 29          # the radar: centre and radius in pixels
TX, TW = 66, 61                 # the text column on the right
NM_PER_MI, NM_PER_KM = 0.868976, 0.539957


def _range():
    """(radius in nm, label, nm per display unit, unit name)."""
    if config.units()["distance"] == "mi":
        return 10 * NM_PER_MI, "10MI", NM_PER_MI, "MI"
    return 15 * NM_PER_KM, "15KM", NM_PER_KM, "KM"


def _ring(prefix, r, segments, color):
    pts = [(CX + r * math.sin(2 * math.pi * i / segments), CY - r * math.cos(2 * math.pi * i / segments)) for i in range(segments + 1)]
    return [{"id": f"{prefix}{i}", "type": "line", "x": round(a[0]), "y": round(a[1]), "x2": round(b[0]), "y2": round(b[1]), "color": color}
            for i, (a, b) in enumerate(zip(pts, pts[1:]))]


def _compass(brg):
    return ("N", "NE", "E", "SE", "S", "SW", "W", "NW")[round(brg / 45) % 8]


def _text(id_, y, text, color, font="tiny"):
    n = {"id": id_, "type": "text", "x": TX, "y": y, "w": TW, "font": font, "text": text, "color": color}
    if sb.text_width(font, text) > TW:
        n.update(overflow="scroll", mode="bounce", speed_px_s=12, pause_ms=1500)
    return n


def radar():
    lat, lon = config.home()
    rng_nm, rng_label, per_unit, unit = _range()
    try:
        planes = adsb.around(lat, lon, math.ceil(rng_nm) + 1)
    except adsb.Unavailable as e:
        return sb.message_scene("FLIGHT RADAR", f"No flight data right now ({e})")
    planes = [p for p in planes if p["dst"] <= rng_nm]
    nodes = _ring("ring", R, 28, GRID) + _ring("half", R // 2, 16, GRID)
    nodes += [{"id": "n", "type": "text", "x": CX - 1, "y": 0, "font": "tiny", "text": "N", "color": DIM},
              {"id": "home", "type": "rect", "x": CX - 1, "y": CY - 1, "w": 2, "h": 2, "fill": WHITE}]
    air = [p for p in planes if not p["ground"]]
    pick = air[0] if air else None
    for i, p in enumerate(sorted(planes, key=lambda p: p is pick)):        # the described one drawn last, on top
        k = R / rng_nm
        x = CX + p["dst"] * k * math.sin(math.radians(p["brg"]))
        y = CY - p["dst"] * k * math.cos(math.radians(p["brg"]))
        color = AMBER if p is pick else GROUND if p["ground"] else WHITE
        if p.get("track") is not None and not p["ground"]:      # a short tail behind it: where it came from
            t = math.radians(p["track"])
            nodes.append({"id": f"p{i}.t", "type": "line", "x": round(x), "y": round(y),
                          "x2": round(x - 3 * math.sin(t)), "y2": round(y + 3 * math.cos(t)), "color": DIM if p is not pick else AMBER})
        nodes.append({"id": f"p{i}", "type": "rect", "x": round(x) - (1 if p is pick else 0), "y": round(y) - (1 if p is pick else 0),
                      "w": 2 if p is pick else 1, "h": 2 if p is pick else 1, "fill": color})
    nodes.append({"id": "range", "type": "text", "x": 0, "y": 59, "font": "tiny", "text": rng_label, "color": DIM})
    if pick:
        r = adsb.route(pick)
        nodes.append(_text("call", 2, pick["callsign"], AMBER, "small"))
        nodes.append(_text("route", 12, f"{r['origin']['iata']}>{r['dest']['iata']}" if r else "Route unknown", WHITE if r else DIM, "small"))
        y = 23
        if pick["type"]:
            nodes.append(_text("type", y, pick["type"], DIM))
            y += 7
        alt = f"{25 * round(pick['alt'] / 25):,} FT" if pick["alt"] is not None else "ALT ?"
        nodes.append(_text("alt", y, alt, WHITE))
        d = pick["dst"] / per_unit
        nodes.append(_text("dist", y + 7, f"{d:.1f} {unit} {_compass(pick['brg'])}", WHITE))
    else:
        nodes.append(_text("none", 2, "No planes", DIM, "small"))
        nodes.append(_text("none2", 12, "in the air", DIM, "small"))
    nodes.append(_text("count", 57, f"{len(planes)} NEARBY" if planes else "", DIM))
    return {"v": 1, "bg": "#000000", "nodes": nodes}


TTL = {"planes": 5}
APPS = {"planes": radar}
TITLES = {"planes": "flight radar"}
STATUS = {"Flight data": lambda: [{"label": n, "state": "warn" if s["error"] else "good",
                                   "text": s["error"] or "ok"} for n, s in adsb.status().items()]}
