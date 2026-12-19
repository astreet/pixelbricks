"""Widget showcase: every font, a marquee, blinking and borders. Copy this file to start a new app."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))


def showcase():
    return {"v": 1, "bg": "#000000", "nodes": [
        {"id": "tiny", "type": "text", "x": 0, "y": 0, "font": "tiny", "text": "tiny 3x5 font: 0123456789", "color": "#888888"},
        {"id": "small", "type": "text", "x": 0, "y": 8, "font": "small", "text": "small 5x7 font", "color": "#ff9600"},
        {"id": "medium", "type": "text", "x": 0, "y": 18, "font": "medium", "w": 80, "text": "Medium", "color": "#ffffff"},
        {"id": "large", "type": "text", "x": 0, "y": 34, "font": "large", "text": "19:52", "color": "#00d2ff"},
        {"id": "box", "type": "rect", "x": 84, "y": 20, "w": 42, "h": 22, "border": "#6e4100", "fill": "#201000"},
        {"id": "blink", "type": "text", "x": 90, "y": 27, "font": "small", "text": "BLINK", "color": "#ff2828",
         "blink_on_ms": 500, "blink_off_ms": 500},
        {"id": "ticker", "type": "marquee", "x": 0, "y": 56, "w": 128, "font": "small", "speed_px_s": 12, "gap": 24,
         "text": "A marquee scrolls locally on the panel at a capped speed.", "color": "#ffdc00"},
    ]}


import time as _time
_TARGET_MS = int(_time.time() * 1000) + 3_600_000   # fixed for the life of this module: the target never moves


def countdown_test():
    """A countdown with a target that never changes: any irregularity in its ticks is the panel's own timing."""
    return {"v": 1, "bg": "#000000", "nodes": [
        {"id": "t", "type": "countdown", "x": 2, "y": 2, "font": "small", "text": "fixed target: {n}s", "color": "#ffdc00", "target_ms": _TARGET_MS, "w": 124},
        {"id": "m", "type": "text", "x": 2, "y": 20, "font": "small", "text": "marquee: this text scrolls on the panel itself, with no help from the server", "color": "#ff9600", "w": 124, "overflow": "scroll", "mode": "loop", "speed_px_s": 12, "pause_ms": 0}]}


APPS = {"demo/widgets": showcase, "demo/countdown": countdown_test}
