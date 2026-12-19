"""Scene builders: turn app data into the scene format the panel renders (docs/SCENE_PROTOCOL.md).

A scene is {"v":1, "bg":"#rrggbb", "nodes":[...]}: absolutely positioned primitives, integer pixels, z-order =
list order. Layout is done here, never on the device.

"""
import hashlib
import json
import sys

import pathlib

W, H = 128, 64
# Font metrics generated from the firmware's own font tables (sim/fontdump.sh), so layout here matches the device exactly.
_fonts_cache = {"mtime": None, "data": {}}


def _fonts_file():
    """fonts.json for the fonts the panel was built with: an extra root's (a private font set, see sim/fonts.sh), else
    the public one beside this file."""
    import config
    for d in config.extra_dirs():
        if (d / "fonts.json").is_file():
            return d / "fonts.json"
    return pathlib.Path(__file__).parent / "fonts.json"


def _fonts():
    f = _fonts_file()
    m = f.stat().st_mtime
    if m != _fonts_cache["mtime"]:
        _fonts_cache.update(mtime=m, data=json.loads(f.read_text()))
    return _fonts_cache["data"]


def text_width(font, s):
    adv = _fonts()[font]["adv"]
    # The built-in 5x7 font is fixed width and draws every code point (the CP437 arrows below 32 too); the others only
    # have printable ASCII
    fixed = adv[0] if len(set(adv)) == 1 else 0
    return sum(adv[ord(c) - 32] if 32 <= ord(c) < 127 else fixed for c in s)


def left_bearing(font, ch):
    """Pixels from the glyph origin to its first lit column. Shift left-aligned text by minus this to line up by ink."""
    return _fonts()[font]["lb"][ord(ch) - 32] if ch and 32 <= ord(ch) < 127 else 0


def cap_center(font, y):
    """Pixel row at the vertical middle of capital letters for text placed with its line box top at y."""
    f = _fonts()[font]
    return y + f["cap_top"] + (f["cap"] - 1) // 2
CHAR_W = 6  # the 'small' font (built-in 5x7) advances 6 px per character, line box 8 px

AMBER = "#ff9600"
DIM = "#6e4100"
RED = "#ff2828"
YELLOW = "#ffdc00"



def _text(id_, x, y, text, color, w=0, align="left", font="small"):
    n = {"id": id_, "type": "text", "x": x, "y": y, "font": font, "text": text, "color": color}
    if w:
        n["w"] = w
    if align != "left":
        n["align"] = align
    return n


def message_scene(title, text):
    """A plain notice for an app that cannot draw yet (e.g. config.NotConfigured): the title, then the reason, which
    scrolls if it does not fit."""
    return {"v": 1, "bg": "#000000", "nodes": [
        _text("hdr", 2, 2, title, AMBER, w=124),
        {"id": "why", "type": "text", "x": 2, "y": 14, "w": 124, "font": "small", "text": text, "color": "#e6e6e6",
         "overflow": "scroll", "speed_px_s": 20, "pause_ms": 1500},
    ]}


def content_hash(scene):
    """Hash of everything except the timestamps, so the server can tell whether the picture really changed."""
    body = {k: v for k, v in scene.items() if k not in ("now_ms", "built_ms")}
    return hashlib.sha1(json.dumps(body, sort_keys=True).encode()).hexdigest()

