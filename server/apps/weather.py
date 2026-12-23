"""Weather: rain radar centred on home. A full-panel map (coast, rivers and rain, drawn by server/weather.py), a white 2x2
dot for us, the time of the radar frame, the measured temperature, a scale bar (10 km or 5 mi) and the weather warnings
in force: the National Weather Service's in the US (no key needed), and those from a root's own source (weather.py)."""
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import config  # noqa: E402
import scene as sb  # noqa: E402
import nws  # noqa: E402
import weather as data  # noqa: E402

DIM, WHITE = "#6e4100", "#e6e6e6"
WARN_COLOUR = {"YELLOW": "#ffd400", "AMBER": "#ff8c00", "RED": "#ff2020"}
DIM_AMOUNT = 0.7     # how much the `dim` node darkens the map under the warnings and the chart (0 none, 1 black)
LINE_PITCH = 7       # 5 px tiny caps + 2 px between lines
MAX_LINES = 7
PAD = 2
RIGHT = 127          # right-aligned text boxes end here; the ink ends 2 px in (the font's trailing blank column)
_last = {"scene": None}


def _frame_clock(t):
    return config.clock(t)


STEP_S = 0.5      # seconds each past frame is shown
HOLD_S = 2.5      # the newest frame (now) is held longer before the loop restarts


def _wrap(text, width):
    """text in rows of whole words, each no wider than width px (a single longer word gets a row of its own). "TO" and
    "FROM" stay with the time after them."""
    words = text.split()
    if len(words) > 2 and words[-2] in ("TO", "FROM"):
        words[-2:] = [" ".join(words[-2:])]
    rows = []
    for word in words:
        if rows and sb.text_width("tiny", f"{rows[-1]} {word}") <= width:
            rows[-1] += f" {word}"
        else:
            rows.append(word)
    return rows


def _warning_lines(warns):
    """One line per weather type of each warning, most severe first, e.g. 'AMBER: WIND TO 00:35' or 'RED: RAIN FROM 21:35'
    (a local source), or the event's own name, 'WINTER STORM WARNING TO 6:00PM' (NWS). A line too long for the room beside the clock wraps onto the next.
    More than MAX_LINES lines ends with a real count of the rest."""
    clock = _frame_clock
    lines = []
    for w in warns:
        tail = (f" TO {clock(w['to'])}" if w["to"] else "") if w["active"] else f" FROM {clock(w['from'])}"
        names = [w["label"]] if w.get("label") else [f"{w['level']}: {t.replace('_', ' ')}" for t in w["types"] or ["WARNING"]]
        for name in names:
            line = f"{name.upper()}{tail}"
            if (line, w["level"]) not in lines:
                lines.append((line, w["level"]))
    if len(lines) > MAX_LINES:
        rest = len(lines) - (MAX_LINES - 1)
        lines = lines[:MAX_LINES - 1] + [(f"+{rest} MORE", lines[MAX_LINES - 1][1])]
    return lines


MINI_X0, MINI_X1, MINI_BASE = 77, 125, data.H - 4          # 48 px = 2 h (6 px per quarter hour); baseline level with the scale bar
MINI_PX_PER_MMH, MINI_MAX_H = 1, 4                         # 1 px per mm/h, cut off at 4 mm/h
MINI_BOX_X, MINI_BOX_Y = 62, 51                            # tinted box to the corner: the symbol (2 px in from its edges) and the plot


# The symbol beside the chart: what the weather is doing now, 11 x 9 dots. Each letter is a colour.
ICON_COLOURS = {"b": "#3ca0ff", "w": "#e6e6e6", "g": "#8c96a0", "y": "#ffd000", "m": "#c8d2ff"}
ICONS = {
    "sun":    (".....y.....", ".y.......y.", "....yyy....", "...yyyyy...", "y..yyyyy..y", "...yyyyy...", "....yyy....", ".y.......y.", ".....y....."),
    "moon":   (".....mmm...", "...mmm.....", "..mmm......", "..mmm......", "..mmm......", "..mmmm.....", "...mmmm..m.", "....mmmmm..", "..........."),
    "partly": ("...y.......", ".y...y.....", "...yy......", "y.yyy.ggg..", "..yy.ggggg.", "....ggggggg", "...gggggggg", "....gggggg.", "..........."),
    "cloud":  ("...........", ".....ggg...", "....ggggg..", "..gggggggg.", ".gggggggggg", "ggggggggggg", ".ggggggggg.", "...........", "..........."),
    "fog":    ("...........", ".ggggggg...", "...........", "...gggggggg", "...........", "ggggggg....", "...........", "..ggggggg..", "..........."),
    "rain":   (".........b.", ".b.......b.", ".b......bbb", "bbb..b..bbb", "bbb..b...b.", ".b..bbb....", "....bbb....", ".....b.....", "..........."),
    "snow":   (".........w.", ".w......www", "www......w.", ".w.........", "...........", ".....w.....", "....www....", ".....w.....", "..........."),
    "storm":  ("....ggg....", "..ggggggg..", ".ggggggggg.", "ggggggggggg", ".....yy....", "....yy.....", "...yyyy....", ".....yy....", "....y......"),
}


def _icon_name(code, day):
    """ICONS name for a WMO weather code."""
    if code in (0, 1):
        return "sun" if day else "moon"
    if code == 2:
        return "partly" if day else "cloud"
    if code in (45, 48):
        return "fog"
    if 71 <= code <= 77 or code in (85, 86):
        return "snow"
    if code >= 95:
        return "storm"
    if code >= 51:
        return "rain"
    return "cloud"


def _icon(x0, y0, name):
    return [{"id": f"icon.{name}.{i}.{j}", "type": "rect", "x": x0 + i, "y": y0 + j, "w": 1, "h": 1, "fill": ICON_COLOURS[on]}
            for j, row in enumerate(ICONS[name]) for i, on in enumerate(row) if on != "."]


AXIS_COLOUR = "#a8a8a8"             # the small chart's baseline and ticks


def _mini_chart(now, om, mo):
    """The short two-hour rain chart for the radar screen, beside a symbol for the weather now: bars (Open-Meteo) and dashes (a local forecast's) on a dimmed patch of the map,
    with ticks at now, +1 h and +2 h under the baseline."""
    box_w, box_h = data.W - MINI_BOX_X, data.H - MINI_BOX_Y
    out = [{"id": "mc.box", "type": "dim", "x": MINI_BOX_X, "y": MINI_BOX_Y, "w": box_w, "h": box_h, "amount": DIM_AMOUNT},
           {"id": "mc.base", "type": "rect", "x": MINI_X0, "y": MINI_BASE, "w": MINI_X1 - MINI_X0, "h": 1, "fill": AXIS_COLOUR}]
    for i, x in enumerate((MINI_X0, (MINI_X0 + MINI_X1) // 2, MINI_X1 - 1)):
        out.append({"id": f"mc.tk{i}", "type": "rect", "x": x, "y": MINI_BASE + 1, "w": 1, "h": 1, "fill": AXIS_COLOUR})
    try:
        conditions = data.current_conditions()
    except Exception:
        conditions = None
    if conditions:                                 # left of the chart: the weather now
        out += _icon(MINI_BOX_X + 2, MINI_BOX_Y + 2, _icon_name(*conditions))
    for n in _rain_marks(now, om, mo, MINI_X0, MINI_X1, MINI_BASE, MINI_PX_PER_MMH, MINI_MAX_H):
        n["id"] = "mc." + n["id"]
        out.append(n)
    return out


def radar_scene(warns=None):
    frames = data.rendered_frames()
    waiting = bool(frames) and data.temp_pending()     # one "Loading" until the temperature is in too, not a screen without it
    if not frames or waiting:
        config.home()                         # no location yet: say so (a notice), rather than "Loading" for ever
        try:
            data.frames()                     # reachable? then the renderer is just still working on the first frames
            msg = "Loading"
        except Exception:
            msg = "No data"
        return {"v": 1, "bg": "#000000", "nodes": [
            {"id": "hdr", "type": "text", "x": 2, "y": 2, "font": "small", "text": "RADAR", "color": DIM},
            {"id": "msg", "type": "text", "x": 2, "y": 14, "font": "small", "text": msg, "color": WHITE}]}
    cx, cy = data.W // 2, data.H // 2
    miles = config.units()["distance"] == "mi"
    bar = round((5 * 1.609344 if miles else 10) / data.KM_PER_PX)     # a 5 mi or 10 km scale bar
    bar_label = "5mi" if miles else "10km"
    # The loop plays on the panel: every frame's map is in the scene, each visible only during its own
    # slice of the loop (oldest to newest, STEP_S each, the newest held for HOLD_S, then repeat).
    loop_ms = round(((len(frames) - 1) * STEP_S + HOLD_S) * 1000)
    window = lambda i: [round(i * STEP_S * 1000), loop_ms if i == len(frames) - 1 else round((i + 1) * STEP_S * 1000)]
    nodes = [{"id": f"map{i}", "type": "image", "x": 0, "y": 0, "w": data.W, "h": data.H, "asset": asset, "hash": h, "show_ms": window(i)}
             for i, (_, asset, h) in enumerate(frames)]
    nodes += [
        {"id": "me", "type": "rect", "x": cx - 1, "y": cy - 1, "w": 2, "h": 2, "fill": WHITE},
        {"id": "scale", "type": "rect", "x": 2, "y": data.H - 4, "w": bar, "h": 1, "fill": DIM},
        {"id": "scale.l", "type": "text", "x": 2 + bar + 2, "y": data.H - 7, "font": "tiny", "text": bar_label, "color": DIM},
    ]
    hdr_at = len(nodes)                      # the clock column's dark tint goes here, once its width is known
    hdr_right = 0                            # right edge of the clock and temperature at their widest, for the warnings to avoid
    # The clock and temperature are now's, not those of the radar picture showing: they stay put while the loop plays.
    now_text = _frame_clock(time.time())
    hdr_right = 2 + sb.text_width("tiny", now_text)
    nodes.append({"id": "time", "type": "text", "x": 2, "y": 2, "font": "tiny", "text": now_text, "color": WHITE})
    temp = data.temp_at(time.time())     # the latest measured temperature
    if temp is not None:
        txt = config.temperature(temp)
        nodes.append({"id": "temp", "type": "text", "x": 2, "y": 2 + LINE_PITCH, "font": "tiny", "text": txt, "color": WHITE})
        dx = 2 + sb.text_width("tiny", txt)      # the font has no degree sign: a 2 x 2 square, level with the top of the digits
        hdr_right = max(hdr_right, dx + 2)
        nodes.append({"id": "temp.d", "type": "rect", "x": dx, "y": 2 + LINE_PITCH, "w": 2, "h": 2, "fill": WHITE})
    hdr_h = 2 + 5 + 2 + (LINE_PITCH if any(n["id"].startswith("temp") for n in nodes) else 0)
    nodes.insert(hdr_at, {"id": "hdr.bg", "type": "dim", "x": 0, "y": 0, "w": hdr_right + 1, "h": hdr_h, "amount": DIM_AMOUNT})
    try:
        om = data.forecast_series()
    except Exception:
        om = None
    mo = data.hourly()
    if om or mo:
        # Bottom right: the short two-hour chart on a dark tint, no text in it. To its left, on the legend's row, the Met
        # Office's chance of rain: the highest among its hourly steps in the next two hours.
        now = time.time()
        nodes += _mini_chart(now, om, mo)
        probs = [p for t, r, p in (mo or []) if now <= t <= now + 7200]
        if probs:       # on the legend's row, right-aligned so the last lit column is the one just before the chart's tint (MINI_BOX_X)
            left = 2 + bar + 2 + sb.text_width("tiny", bar_label) + 4
            nodes.append({"id": "prob", "type": "text", "x": left, "y": data.H - 7, "w": MINI_BOX_X + 1 - left, "font": "tiny",
                          "align": "right", "text": f"Rain {max(probs)}%", "color": DIM})
    # Warnings that cover home go in the top right corner, beside the clock and temperature: coloured text on a dark tint
    # over the map, wrapped onto as many rows as it takes.
    warns = _warnings() if warns is None else warns     # (the simulated-warning apps pass their own)
    if warns:
        room = data.W - hdr_right - 2 - 3                # clear of the clock column, and the box's own padding
        rows = [(row, level) for text, level in _warning_lines(warns) for row in _wrap(text, room)]
        box_w, box_h = max(sb.text_width("tiny", t) for t, _ in rows) + 3, PAD + LINE_PITCH * len(rows) - 2 + PAD
        nodes.append({"id": "warn", "type": "dim", "x": data.W - box_w, "y": 0, "w": box_w, "h": box_h, "amount": DIM_AMOUNT})
        for i, (text, level) in enumerate(rows):
            nodes.append({"id": f"warn.{i}", "type": "text", "x": data.W - box_w, "y": PAD + i * LINE_PITCH,
                          "w": RIGHT - (data.W - box_w), "font": "tiny", "align": "right", "text": text, "color": WARN_COLOUR[level]})
    return {"v": 1, "bg": "#000000", "loop_ms": loop_ms, "built_ms": int(time.time() * 1000), "nodes": nodes}


# ---- rain chart: the next two hours -------------------------------------------------------------------------------------
# x is time from now to +2 h (112 px, so 14 px per quarter hour), y is rain rate in mm/h (10 px per mm/h, up to 4).
# Blue bars: Open-Meteo, every quarter hour (mm in the quarter x 4 = mm/h). White dashes: a local forecast's hourly rate, one per
# hourly step that falls inside the window. They are different models and the chart simply shows both.
PX0, PX1 = 12, 124                 # plot area x range, 112 px = 2 h
BASE_Y, PX_PER_MMH, MAX_MMH = 52, 10, 4
CHART_BLUE, GRID = "#008cff", "#2a1800"


def _rain_marks(now, om, mo, x0, x1, base_y, px_per_mmh, max_h):
    """Nodes for the two forecasts over the next two hours inside [x0, x1): a local forecast as solid white columns, its hourly rate
    held across its whole hour, and blue bars from Open-Meteo (quarter-hour mm x 4 = mm/h) in front. Both stand on the baseline
    side by side with no gaps and are cut off at max_h px (at least 1 px when there is any rain). Zero rain draws nothing."""
    px = lambda t: x0 + (t - now) / 7200 * (x1 - x0)
    height = lambda mmh: max(1, round(min(max_h, mmh * px_per_mmh))) if mmh > 0 else 0
    marks = []
    rows = sorted(mo or [])
    for i, (t, rate, _) in enumerate(rows):
        end = rows[i + 1][0] if i + 1 < len(rows) else t + 3600
        a, b, h = max(x0, round(px(t))), min(x1, round(px(end))), height(rate)
        if b > a and h:
            marks.append({"id": f"mo{i}", "type": "rect", "x": a, "y": base_y - h, "w": b - a, "h": h, "fill": WHITE})
    for i, (t0, mm) in enumerate(om or []):
        a, b, h = max(x0, round(px(t0))), min(x1, round(px(t0 + 900))), height(mm * 4)
        if b > a and h:
            marks.append({"id": f"b{i}", "type": "rect", "x": a, "y": base_y - h, "w": b - a, "h": h, "fill": CHART_BLUE})
    return marks


def chart_scene():
    config.home()                             # no location yet: the notice says to set it
    now = time.time()
    om = None
    try:
        om = data.forecast_series()
    except Exception:
        pass
    mo = data.hourly()
    if not om and not mo:
        return {"v": 1, "bg": "#000000", "nodes": [
            {"id": "t", "type": "text", "x": 2, "y": 2, "font": "tiny", "text": "RAIN NEXT 2H", "color": DIM},
            {"id": "m", "type": "text", "x": 2, "y": 14, "font": "small", "text": "No data", "color": WHITE}]}
    px = lambda t: PX0 + (t - now) / 7200 * (PX1 - PX0)
    nodes = [{"id": "title", "type": "text", "x": 2, "y": 2, "font": "tiny", "text": "RAIN NEXT 2H", "color": WHITE}]
    if mo:
        probs = [p for t, r, p in mo if now <= t <= now + 7200]      # only the hourly steps still ahead of us
        if probs:
            txt = f"PROB {max(probs)}%"
            nodes.append({"id": "prob", "type": "text", "x": PX1 - 40, "y": 2, "w": 40, "font": "tiny", "align": "right", "text": txt, "color": DIM})
    for mmh in (2, 4):                                            # gridlines and their labels
        y = BASE_Y - mmh * PX_PER_MMH
        nodes.append({"id": f"g{mmh}", "type": "rect", "x": PX0, "y": y, "w": PX1 - PX0, "h": 1, "fill": GRID})
        nodes.append({"id": f"gl{mmh}", "type": "text", "x": 2, "y": y - 2, "font": "tiny", "text": str(mmh), "color": DIM})
    nodes.append({"id": "gl0", "type": "text", "x": 2, "y": BASE_Y - 2, "font": "tiny", "text": "0", "color": DIM})
    nodes.append({"id": "base", "type": "rect", "x": PX0, "y": BASE_Y, "w": PX1 - PX0, "h": 1, "fill": DIM})
    for i, (x, label, align) in enumerate([(PX0, "NOW", "left"), ((PX0 + PX1) // 2 - 6, "+1H", "left"), (PX1 - 24, "+2H", "right")]):
        tick_x = {0: PX0, 1: (PX0 + PX1) // 2, 2: PX1 - 1}[i]
        nodes.append({"id": f"tk{i}", "type": "rect", "x": tick_x, "y": BASE_Y + 1, "w": 1, "h": 2, "fill": DIM})
        n = {"id": f"xl{i}", "type": "text", "x": x, "y": BASE_Y + 4, "font": "tiny", "text": label, "color": DIM}
        if align == "right":
            n.update(w=24, align="right")
        nodes.append(n)
    nodes += _rain_marks(now, om, mo, PX0, PX1, BASE_Y, PX_PER_MMH, MAX_MMH * PX_PER_MMH)
    return {"v": 1, "bg": "#000000", "built_ms": int(now * 1000), "nodes": nodes}


def _warnings():
    """Warnings in force at home: the NWS's (US) and a root's own source's (data.local_warnings), most severe first."""
    order = {"RED": 0, "AMBER": 1, "YELLOW": 2}
    return sorted(data.local_warnings() + nws.at_home(), key=lambda w: (order[w["level"]], not w["active"], w["from"] or 0))


def _simulated(level, types, hours):
    """A made-up warning in force until the top of the hour `hours` from now, to see how a real one would look on the panel."""
    end = (int(time.time() // 3600) + hours) * 3600
    return [{"level": level, "types": types, "from": None, "to": end, "active": True}]


TTL = {"weather": 0.1}   # the radar loop is rebuilt as its frames advance
APPS = {"weather": radar_scene, "weather/chart": chart_scene}

# Made-up warnings, for working on how they look. They look real, so they are only listed with "test_screens": true in
# config.json (read when this file loads: restart the server after setting it).
if config.get("test_screens"):
    APPS.update({
        "weather/sim-amber": lambda: radar_scene(_simulated("AMBER", ["WIND", "RAIN"], 3)),
        "weather/sim-red": lambda: radar_scene(_simulated("RED", ["RAIN"], 2)),
        "weather/sim-nws": lambda: radar_scene([{**_simulated("AMBER", [], 3)[0], "label": "Winter Storm Warning"},
                                                {**_simulated("YELLOW", [], 5)[0], "label": "Severe Thunderstorm Watch"}])})
