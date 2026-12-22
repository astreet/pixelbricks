"""The smallest useful app: the time, a greeting and a counter the phone can bump (examples/plugins/hello).

Copy this file into the apps/ directory of a root listed in config.json "extra", and name it in that root's show.json
(docs/WRITING_APPS.md). It shows up in the phone app's Preview tab within seconds, and every save after that is on the preview (and the panel, if it is
showing it) a moment later. See docs/PLUGINS.md and docs/SCENE_PROTOCOL.md.
"""
import pathlib
import time

import config        # the server's helpers: the server puts its own folder on the import path for apps
import scene as sb

COUNT = pathlib.Path(__file__).resolve().parent / ".hello_count"   # written by the hello plugin's route
GREETING = "Hello from your app!"


def hello():
    now = config.clock(time.time())                       # "18:05", or "6:05PM" with a 12-hour clock
    count = COUNT.read_text().strip() if COUNT.exists() else "0"
    return {"v": 1, "bg": "#000000", "nodes": [
        {"id": "time", "type": "text", "x": 2, "y": 2, "font": "large", "text": now, "color": "#00d2ff"},
        # a line too long for the panel scrolls on the panel itself (overflow "scroll"), never cut off
        {"id": "hi", "type": "text", "x": 2, "y": 30, "w": 124, "font": "small", "text": GREETING, "color": "#ff9600",
         "overflow": "scroll"},
        # the server knows the panel's font widths, so text can be laid out exactly: here, right-aligned at x 126
        {"id": "count", "type": "text", "x": 126 - sb.text_width("small", f"tapped {count}"), "y": 48, "font": "small",
         "text": f"tapped {count}", "color": "#e6e6e6"},
    ]}


APPS = {"hello": hello}
TTL = {"hello": 2}   # rebuild every 2 s: the time and the count change
