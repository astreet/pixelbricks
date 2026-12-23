"""Flight: one flight followed from the gate to two hours after it lands (server/flight_tracker.py), started from the box
under the preview when this app is chosen. Two pages take turns: the details (airline logo, route, where it is, when it
lands), then a globe with the way flown, the way still to go and the plane, drawn a different way each time round. While
the plane is close enough to see from home (overhead, or in the window set for the flight radar) the flight radar's card
of it is shown instead. Needs a FlightAware key (Settings); positions come free from ADS-B.
"""
import math
import pathlib
import re
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import adsb  # noqa: E402
import aeroapi  # noqa: E402
import airline_logos  # noqa: E402
import config  # noqa: E402
import flight_tracker as tracker  # noqa: E402
import places  # noqa: E402
import planecard  # noqa: E402
import radar_routes  # noqa: E402
import scene as sb  # noqa: E402

AMBER, WHITE, DIM, LOOK = planecard.AMBER, planecard.WHITE, planecard.DIM, planecard.LOOK
DONE = "#8a5200"                       # the way still to go on the globe
COAST, RIM = "#2a6a8a", "#0e2230"      # outlines on black
W, MARGIN, RIGHT, LOGO = 128, 2, 127, 31
ROOM = W - 2 * MARGIN                  # a full row of text: ink from the left margin to the right one
Y_CALL, Y_ROUTE, Y_DETAIL, Y_STATS = 2, 10, 26, 35     # text row tops (the route's big capitals take rows 11..23)

DETAIL_MS, GLOBE_MS = 15000, 15000
GLOBE_CX, GLOBE_CY = W // 2, 46        # a globe that fills the panel: the route runs across at this row, under the text
GLOBE_FIT_PX = 96                      # the route spans about this many pixels across the middle of the turn
GLOBE_R_MIN, GLOBE_R_MAX = 31, 600     # radius: never smaller than the panel's height, nor zoomed past the coastline's detail
GLOBE_END_ZOOM = 3                     # the close views are this much closer in
GLOBE_TEXT_W = 60                      # the globe page's text: the room left of the small globe
TEXT_DIM = 0.75                        # how much the patch under that text darkens the globe
TAXI_KT = 3
FRESH_S = 120          # a position this recent says what phase it is in before the flight record catches up
STALE_SHOW_S = 5 * 60  # an older position says how old it is
LOOK_NEAR_NM = 30      # this close to home: ask the feed whether it can be seen

# a short line a little too long for its box scrolls to its end and back; on the globe page it loops round instead
SHORT_SCROLL = {"overflow": "scroll", "mode": "bounce", "speed_px_s": 24, "pause_ms": 1500, "pause_end_ms": 1500}
LOOP_SCROLL = {"overflow": "scroll", "mode": "loop", "gap": 12, "speed_px_s": 24, "pause_ms": 0}

TYPE_NAMES = {
    "A19N": "A319neo", "A20N": "A320neo", "A21N": "A321neo", "A319": "A319", "A320": "A320", "A321": "A321",
    "A332": "A330-200", "A333": "A330-300", "A339": "A330-900", "A359": "A350-900", "A35K": "A350-1000",
    "A388": "A380-800", "A343": "A340-300", "A346": "A340-600",
    "B737": "737-700", "B738": "737-800", "B739": "737-900", "B38M": "737 MAX 8", "B39M": "737 MAX 9",
    "B744": "747-400", "B748": "747-8", "B752": "757-200", "B763": "767-300", "B772": "777-200", "B77L": "777-200LR",
    "B77W": "777-300ER", "B788": "787-8", "B789": "787-9", "B78X": "787-10",
    "E170": "E170", "E75L": "E175", "E190": "E190", "E195": "E195", "E290": "E190-E2", "E295": "E195-E2",
    "DH8D": "Dash 8 Q400", "AT76": "ATR 72", "CRJ9": "CRJ900", "BCS1": "A220-100", "BCS3": "A220-300",
    "C25A": "Citation CJ2", "PC24": "Pilatus PC-24", "GLF6": "Gulfstream G650", "F900": "Falcon 900",
}


def _text(id_, x, y, text, color, w=0, font="small", **kw):
    """Text whose first lit pixel lands on column x."""
    x -= sb.left_bearing(font, text[0])
    n = {"id": id_, "type": "text", "x": x, "y": y, "font": font, "text": text, "color": color, **kw}
    if w:
        n["w"] = w + sb.left_bearing(font, text[0])
    return n


def _fits(text, width, font="small"):
    """Whether text is shown still in a box for `width` px of ink (a box one wider: the renderer counts the gap after the
    last letter)."""
    return sb.text_width(font, text) <= width + 1


def _until(t, now):
    """'2h14', '25m', 'now'."""
    m = round((t - now) / 60)
    if m <= 0:
        return "now"
    return f"{m // 60}h{m % 60:02d}" if m >= 60 else f"{m}m"


def _phase(s, now):
    """(in the air, taxiing)."""
    f, p = s["flight"], s.get("pos")
    fresh = p and now - p["t"] < FRESH_S
    air = bool(f.get("off") or (fresh and not p.get("ground") and not f.get("on")))
    taxi = bool(fresh and p.get("ground") and (p.get("gs") or 0) >= TAXI_KT)
    if not air and f.get("out") and not f.get("on"):      # left the gate, not off yet: taxiing out
        taxi = True
    return air, taxi


def _at(a, width, font="small", taxi=False):
    """("Taxiing ")"at <airport>", with as much of the airport's name as fits in width px, else its code."""
    lead = "Taxiing at " if taxi else "at "
    name = re.sub(r"\s+(Intl|International|Airport)\.?$", "", a.get("name") or "").strip()
    city, code = a.get("city") or "", a.get("iata") or a.get("icao") or "?"
    full = name if not city or city.lower() in name.lower() else f"{city} {name}"
    for n in (full.strip() or city, name, code):
        if n and _fits(lead + n, width, font):
            return lead + n
    return lead + code


def _first_fit(width, *texts):
    """The first of the wordings that fits, else the first (it scrolls)."""
    return next((t for t in texts if _fits(t, width)), texts[0])


def status_lines(s, now):
    """The details page's three lines (height and speed, where, when) as (text, colour), for the flight's phase."""
    f, p = s["flight"], s.get("pos")
    air, taxi = _phase(s, now)
    room = ROOM
    if f.get("on"):
        return [(f"Landed {config.clock(f['on'])}", AMBER), (_at(f["dest"], room, taxi=taxi), LOOK), ("", DIM)]
    if not air:
        out = f.get("est_out") or f.get("sched_out")
        if f.get("out"):
            first = f"Left gate {config.clock(f['out'])}"
        elif out:
            first = f"Departs {config.clock(out)}"
            if out > now:
                first = _first_fit(room, f"{first} in {_until(out, now)}", f"{first}, {_until(out, now)}",
                                   f"{first} {_until(out, now)}")
        else:
            first = "Not departed"
        on = f.get("est_on") or f.get("sched_on")
        return [(first, AMBER), (_at(f["origin"], room, taxi=taxi), LOOK), (f"Lands {config.clock(on)}" if on else "", DIM)]
    lines = []
    if p:
        lines.append((f"{25 * round((p.get('alt') or 0) / 25):,}ft" + (f" {5 * round(p['gs'] / 5)}kt" if p.get("gs") is not None else ""), AMBER))
        where = places.describe(p["lat"], p["lon"])
        old = f", {_until(now, p['t'])} ago" if now - p["t"] > STALE_SHOW_S else ""
        lines.append(((f"Over {where}" if where else "Position known") + old, LOOK))
    else:
        lines += [("In the air", AMBER), ("No position yet", DIM)]
    on = f.get("est_on")
    if not on:
        lines.append(("No arrival estimate", DIM))
    else:
        lead, due = f"Lands {config.clock(on)}", _until(on, now)
        lines.append((f"{lead}, due now" if due == "now" else
                      _first_fit(room, f"{lead}, in {due}", f"{lead}, {due}"), WHITE))
    return lines


def _detail_page(s, now):
    f = s["flight"]
    o, d = f["origin"]["iata"] or "?", f["dest"]["iata"] or "?"
    logo = airline_logos.lookup(f["callsign"])
    x0 = MARGIN + LOGO + 2 if logo else MARGIN
    room = RIGHT - x0
    nodes = []
    if logo:
        nodes.append({"id": "logo", "type": "image", "x": MARGIN, "y": MARGIN, "w": LOGO, "h": LOGO, "asset": logo[0], "hash": logo[1]})
    nodes.append(_text("callsign", x0, Y_CALL, f["ident"], AMBER, w=room))
    if planecard._route_width(o, d) <= room:
        nodes += planecard._route(o, d, x0, Y_ROUTE)
    else:
        nodes.append(_text("headline", x0, Y_ROUTE + 4, f"{o}>{d}", WHITE, w=room))
    kind = TYPE_NAMES.get(f["type"], f["type"]) or radar_routes._airline(f["callsign"])
    if kind:
        nodes.append(_text("detail", x0, Y_DETAIL, kind, DIM, w=room, **({} if _fits(kind, room) else SHORT_SCROLL)))
    for i, (text, color) in enumerate(status_lines(s, now)):
        if text:
            nodes.append(_text(f"st{i}", MARGIN, Y_STATS + 9 * i, text, color, w=ROOM + 1,
                               **({} if _fits(text, ROOM) else SHORT_SCROLL)))
    return nodes


def _globe_data(s, now):
    f = s["flight"]
    o, d = f["origin"]["iata"] or "?", f["dest"]["iata"] or "?"
    marks = [[a["lat"], a["lon"]] for a in (f["origin"], f["dest"]) if "lat" in a]
    flown = [[t[1], t[2]] for t in s.get("track", [])]
    if _phase(s, now)[0] and marks and flown:
        flown = [marks[0]] + flown
    ahead, dotted = tracker.ahead(s), False
    if not ahead and not f.get("on") and len(marks) == 2:      # no filed route: just the direction, dotted
        ahead, dotted = [[s["pos"]["lat"], s["pos"]["lon"]] if s.get("pos") else marks[0], marks[1]], True
    g = {"flown": tracker.densify(flown), "ahead": tracker.densify(ahead), "ahead_dotted": dotted, "marks": marks,
         "mark_labels": [o, d][:len(marks)]}
    if marks:
        g["from"], g["to"] = marks[0], marks[-1]
    if s.get("pos") and not f.get("on"):
        g["plane"] = [s["pos"]["lat"], s["pos"]["lon"]]
    return g


def globe_styles(marks):
    """The ways the globe page is drawn, in the order they come round: the settings of each one's globe node."""
    span = tracker.km(*marks) / 6371 if len(marks) == 2 else 0        # the route's angle at the Earth's centre (radians)
    # the radius at which the route spans about GLOBE_FIT_PX across the middle of the view
    r = round(min(GLOBE_R_MAX, max(GLOBE_R_MIN, GLOBE_FIT_PX / 2 / math.sin(span / 2)))) if span > 1e-3 else GLOBE_R_MAX
    close = min(GLOBE_R_MAX, r * GLOBE_END_ZOOM)
    full = {"x": GLOBE_CX, "y": GLOBE_CY}                     # fills the panel, the route across row GLOBE_CY
    small = {"x": RIGHT - 2 - 29, "y": 32, "w": 29}           # the whole globe on the right, beside the text
    colours = {"flown_color": AMBER, "ahead_color": DONE, "mark_color": WHITE}
    blue = {"coast": COAST, "rim": RIM, **colours}
    wide = {**full, **blue, "align": "route", "limb": True, "rim": False, "ahead_color": "#707070"}
    return [
        {**small, **blue, "rim": COAST, "grid_deg": 30, "grid_color": "#0c2a38"},                     # desk globe
        {**wide, "w": r},                                                                              # wide view
        {**small, **colours, "coast": "#0a1450", "land": "#0a1450", "rim": "#2a8aaa", "grid_deg": 15,
         "grid_color": "#1e6a88"},                                                                     # wireframe
        {**small, **colours, "ocean": "#000008", "land": "#06304e", "coast": "#4a9ad0", "rim": "#1a3a60"},   # deep sphere
        {**full, "w": r, "align": "route", "coast": "#00a040", "grid_deg": 10, "grid_color": "#00300f", "rim": False,
         "flown_color": "#60ff90", "ahead_color": "#007a30", "mark_color": "#a0ffc0", "plane_color": "#e0ffe0"},  # phosphor
        {**full, **blue, "w": close, "align": "heading", "hold_ms": 1000},                             # flyover
        {**wide, "w": close},                                                                          # close view
    ]


def _globe_text(s, now):
    """The text over the globe: flight, route, how long to go (or when it leaves), where it is, how far is left."""
    f, p = s["flight"], s.get("pos")
    o, d = f["origin"]["iata"] or "?", f["dest"]["iata"] or "?"
    air, taxi = _phase(s, now)
    lines = []
    if f.get("on"):
        lines.append((f"Landed {config.clock(f['on'])}", AMBER))
        if taxi:
            lines.append((_at(f["dest"], GLOBE_TEXT_W, "tiny", taxi=True), LOOK))
    elif not air:
        out = f.get("est_out") or f.get("sched_out")
        lines.append((f"Left gate {config.clock(f['out'])}" if f.get("out") else
                      f"Departs {config.clock(out)}" if out else "Not departed", AMBER))
        if taxi:
            lines.append((_at(f["origin"], GLOBE_TEXT_W, "tiny", taxi=True), LOOK))
    else:
        if f.get("est_on"):
            left = _until(f["est_on"], now)
            lines.append(("Landing now" if left == "now" else f"{left} to go", AMBER))
        if p:
            where = places.describe(p["lat"], p["lon"])
            if where:
                lines.append((f"Over {where}", LOOK))
            if "lat" in f["dest"]:
                lines.append((f"{d} {round(tracker.km([p['lat'], p['lon']], [f['dest']['lat'], f['dest']['lon']]) / 1.852):,}nm", DIM))
    return ([("g.call", Y_CALL, f["ident"], AMBER, "small"), ("g.route", 11, f"{o}>{d}", WHITE, "small")]
            + [(f"g.l{i}", 22 + 7 * i, text, color, "tiny") for i, (text, color) in enumerate(lines)])


def tracker_scene(s, now):
    gdata = _globe_data(s, now)
    styles = globe_styles(gdata["marks"])
    period = DETAIL_MS + GLOBE_MS
    nodes = _detail_page(s, now)
    for n in nodes:                                   # the details come round before every globe
        n["show_ms"], n["show_period_ms"] = [0, DETAIL_MS], period
    for k, style in enumerate(styles):
        nodes.append({"id": f"globe{k}", "type": "globe", "show_ms": [k * period + DETAIL_MS, (k + 1) * period],
                      "plane_color": "#ff2828", "plane_blink_on_ms": 700, "plane_blink_off_ms": 300, "hold_ms": 1500,
                      "clip": [0, 0, W, 64], **style})
    # the text sits top left over the globe, on a patch darkened to just past it (2 px round the ink); a line wider than
    # the room left of the small globe loops round in it
    texts = _globe_text(s, now)
    ink_w = min(GLOBE_TEXT_W, max(sb.text_width(font, text) - 1 for _, _, text, _, font in texts))
    ink_b = max(y + (5 if font == "tiny" else 7) for _, y, _, _, font in texts)
    over = [{"id": "g.dim", "type": "dim", "x": 0, "y": 0, "w": MARGIN + ink_w + 2, "h": ink_b + 2, "amount": TEXT_DIM}]
    over += [_text(i, MARGIN, y, text, color, w=ink_w + 1, font=font, **({} if _fits(text, ink_w, font) else LOOP_SCROLL))
             for i, y, text, color, font in texts]
    for n in over:
        n["show_ms"], n["show_period_ms"] = [DETAIL_MS, period], period
    return {"v": 1, "bg": "#000000", "built_ms": int(now * 1000), "loop_ms": period * len(styles), "globe": gdata,
            "nodes": nodes + over}                    # the patch and text are drawn over the globe: after it in the list


def seen_from_home(s):
    """The flight radar's card of the followed plane while it can be seen from home, else None."""
    f, p = s["flight"], s.get("pos")
    if not p or f.get("on"):
        return None
    try:
        home = config.home()
        if adsb.km([p["lat"], p["lon"]], home) / 1.852 > LOOK_NEAR_NM:
            return None
        a = adsb.by_callsign(f["callsign"])
    except (config.NotConfigured, adsb.Unavailable):
        return None
    if not a or a["age"] > 60:
        return None
    a["brg"], a["dst"] = adsb.bearing_distance(home[0], home[1], a["lat"], a["lon"])
    view = planecard.window()
    if not planecard.in_view(a, view):
        return None
    route = {"origin": f["origin"]["iata"], "dest": f["dest"]["iata"], "flight": f["ident"],
             "airline": radar_routes._airline(f["callsign"])}
    return planecard.card_scene(a, route, [a], view)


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
            _text("how", 2, 26, "Type a flight number under the preview", DIM, w=124, font="tiny", **SHORT_SCROLL)]}
    return seen_from_home(s) or tracker_scene(s, now)


TTL = {"flight": 5}
CAN_RESTORE = {"flight": lambda: tracker.current() is not None}   # not one that finished in the night
APPS = {"flight": flight_scene}
TITLES = {"flight": "flight tracker"}
SETTINGS = {"flight": [{
    "title": "FlightAware",
    "note": "The tracker follows one flight (schedule, route, arrival time). The key is from FlightAware AeroAPI "
            "(flightaware.com/aeroapi/portal): the Personal tier has no monthly fee and includes a few dollars of calls a "
            "month (signing up may ask for a card). Calls stop at $5 a month. It stays on this computer.",
    "keys": {"aeroapi_key": "AeroAPI key"},
}]}
