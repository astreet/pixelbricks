"""Flight: one flight followed from the gate to its arrival (server/flight_tracker.py), started from the box under the
preview when this app is chosen. Two pages take turns: the details (where it is, when it lands), then a globe with the
way flown, the way still to go and the plane. Needs a FlightAware key (Setup page); positions come free from ADS-B.
"""
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import aeroapi  # noqa: E402
import config  # noqa: E402
import flight_tracker as tracker  # noqa: E402
import scene as sb  # noqa: E402

AMBER, WHITE, DIM, LOOK = "#ff9600", "#e6e6e6", "#8c8c8c", "#00d2ff"
COAST, RIM, AHEAD = "#1e5a8c", "#1e5a8c", "#6e4100"
DETAIL_MS, GLOBE_MS = 6000, 10000
TAXI_KT = 3
FRESH_S = 120          # a position this recent says what phase it is in before the flight record catches up


def _text(id_, x, y, text, color, w=124, font="small", **kw):
    n = {"id": id_, "type": "text", "x": x, "y": y, "w": w, "font": font, "text": text, "color": color, **kw}
    if sb.text_width(font, text) > w:
        n.update(overflow="scroll", mode="bounce", speed_px_s=12, pause_ms=1500)
    return n


def _until(t, now):
    m = round((t - now) / 60)
    if m <= 0:
        return "now"
    return f"{m // 60}h {m % 60:02d}m" if m >= 60 else f"{m}m"


def _phase(s, now):
    """(in the air, taxiing)."""
    f, p = s["flight"], s.get("pos")
    fresh = p and now - p["t"] < FRESH_S
    air = bool(f.get("off") or (fresh and not p.get("ground") and not f.get("on")))
    taxi = bool(fresh and p.get("ground") and (p.get("gs") or 0) >= TAXI_KT)
    if not air and f.get("out") and not f.get("on"):      # left the gate, not off yet: taxiing out
        taxi = True
    return air, taxi


def _distance(km_):
    if config.units()["distance"] == "mi":
        return f"{round(km_ / 1.609344):,} mi"
    return f"{round(km_):,} km"


def status_lines(s, now):
    """Three lines for the details page, as (text, colour)."""
    f, p = s["flight"], s.get("pos")
    air, taxi = _phase(s, now)
    o, d = f["origin"]["iata"] or "?", f["dest"]["iata"] or "?"
    if f.get("on"):
        return [(f"Landed {config.clock(f['on'])}", AMBER), (f"Taxiing at {d}" if taxi else f"At {d}", LOOK), ("", DIM)]
    if not air:
        out = f.get("est_out") or f.get("sched_out")
        first = (f"Left gate {config.clock(f['out'])}" if f.get("out") else
                 f"Departs {config.clock(out)}" + (f", in {_until(out, now)}" if out > now else "") if out else "Not departed")
        on = f.get("est_on") or f.get("sched_on")
        return [(first, AMBER), (f"Taxiing at {o}" if taxi else f"At {o}", LOOK), (f"Lands {config.clock(on)}" if on else "", DIM)]
    lines = []
    if p:
        lines.append((f"{25 * round((p.get('alt') or 0) / 25):,}ft" + (f" {5 * round(p['gs'] / 5)}kt" if p.get("gs") is not None else ""), AMBER))
        left = tracker._dest_km(s, p)
        lines.append((f"{_distance(left)} to {d}" if left is not None else "Position known", LOOK))
    else:
        lines += [("In the air", AMBER), ("No position yet", DIM)]
    on = f.get("est_on")
    due = _until(on, now) if on else None
    lines.append((f"Lands {config.clock(on)}, " + ("due now" if due == "now" else f"in {due}") if on else "No arrival estimate",
                  WHITE if on else DIM))
    return lines


def _shown(nodes, window, period):
    for n in nodes:
        n["show_ms"], n["show_period_ms"] = list(window), period
    return nodes


def flight_scene():
    now = time.time()
    s = tracker.current()
    if not s and not aeroapi.available():       # say what is missing, on the panel itself
        return {"v": 1, "bg": "#000000", "nodes": [
            _text("hdr", 2, 2, "FLIGHT TRACKER", DIM),
            _text("msg", 2, 14, "No API key", AMBER),
            _text("how", 2, 28, "Add a FlightAware", WHITE),
            _text("how2", 2, 38, "key in this app's", WHITE),
            _text("how3", 2, 48, "settings", WHITE)]}
    if not s:
        return {"v": 1, "bg": "#000000", "nodes": [
            _text("hdr", 2, 2, "FLIGHT TRACKER", DIM),
            _text("msg", 2, 14, "No flight tracked", WHITE),
            _text("how", 2, 26, "Choose this app in the phone app and type a flight number under the preview", DIM, font="tiny")]}
    f = s["flight"]
    o, d = f["origin"]["iata"] or "?", f["dest"]["iata"] or "?"
    period = DETAIL_MS + GLOBE_MS
    detail = [_text("ident", 2, 2, f["ident"], AMBER), _text("route", 2, 12, f"{o} > {d}", WHITE),
              _text("type", 2, 22, " ".join(x for x in (f["type"], f["reg"]) if x), DIM, font="tiny")]
    for i, (text, color) in enumerate(status_lines(s, now)):
        if text:
            detail.append(_text(f"st{i}", 2, 32 + 9 * i, text, color))
    nodes = _shown(detail, (0, DETAIL_MS), period)

    marks = [[a["lat"], a["lon"]] for a in (f["origin"], f["dest"]) if "lat" in a]
    flown = [[t[1], t[2]] for t in s.get("track", [])]
    air, _ = _phase(s, now)
    if air and marks and flown:
        flown = [marks[0]] + flown
    ahead, dotted = tracker.ahead(s), False
    if not ahead and not f.get("on") and len(marks) == 2:      # no filed route: just the direction, dotted
        ahead, dotted = [[s["pos"]["lat"], s["pos"]["lon"]] if s.get("pos") else marks[0], marks[1]], True
    plane = [s["pos"]["lat"], s["pos"]["lon"]] if s.get("pos") and not f.get("on") else None
    gdata = {"flown": tracker.densify(flown), "ahead": tracker.densify(ahead), "ahead_dotted": dotted, "marks": marks,
             "mark_labels": [o, d][:len(marks)]}
    if marks:
        gdata["from"], gdata["to"] = marks[0], marks[-1]
    if plane:
        gdata["plane"] = plane
    nodes.append({"id": "globe", "type": "globe", "x": 97, "y": 32, "w": 29, "coast": COAST, "rim": RIM, "grid_deg": 30,
                  "grid_color": "#0c2a38", "flown_color": AMBER, "ahead_color": AHEAD, "mark_color": WHITE,
                  "plane_color": "#ff2828", "plane_blink_on_ms": 700, "plane_blink_off_ms": 300, "hold_ms": 1500,
                  "show_ms": [DETAIL_MS, period]})
    if air and not f.get("on") and f.get("est_on"):
        left = _until(f["est_on"], now)
        first = "Landing now" if left == "now" else f"{left} to go"
    else:
        first = status_lines(s, now)[0][0]
    side = [_text("g.ident", 2, 2, f["ident"], AMBER, w=62), _text("g.route", 2, 12, f"{o}>{d}", WHITE, w=62),
            _text("g.st", 2, 24, first, DIM, w=62, font="tiny")]
    nodes += _shown(side, (DETAIL_MS, period), period)
    return {"v": 1, "bg": "#000000", "loop_ms": period, "built_ms": int(now * 1000), "globe": gdata, "nodes": nodes}


TTL = {"flight": 5}
APPS = {"flight": flight_scene}
TITLES = {"flight": "flight tracker"}
SETTINGS = {"flight": [{
    "title": "FlightAware",
    "note": "The tracker follows one flight (schedule, route, arrival time). The key is from FlightAware AeroAPI "
            "(flightaware.com/aeroapi/portal): the Personal tier has no monthly fee and includes a few dollars of calls a "
            "month (signing up may ask for a card). Calls stop at $5 a month. It stays on this computer.",
    "keys": {"aeroapi_key": "AeroAPI key"},
}]}
