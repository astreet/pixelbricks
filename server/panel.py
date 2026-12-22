"""Which app the panel shows (panel.json in the config directory), shared by the server and the apps that switch the panel themselves (an app
may put itself on, e.g. a tracker when something is followed, and hand back when it is done)."""
import json
from pathlib import Path

import config

STATE_FILE = config.state_file("panel.json", old=Path(__file__).parent / "state.json")
OFF_APP = "off"


def default_app():
    """What the panel shows when nothing else has been chosen (config "default_app")."""
    return config.get("default_app") or "weather"      # with no location yet it says to set it on the Setup tab


def _state():
    try:
        return json.loads(STATE_FILE.read_text())
    except Exception:
        return {}


def panel_app():
    return _state().get("panel_app") or default_app()


def set_panel_app(name):
    """Switch the panel. Turning it off (from the phone or the night schedule) remembers what it showed, for the
    morning (schedule.py)."""
    s = _state()
    cur = s.get("panel_app") or default_app()
    if name == OFF_APP and cur != OFF_APP:
        s["before_off"] = cur
    s["panel_app"] = name
    STATE_FILE.write_text(json.dumps(s))


def before_off():
    """The app the panel showed before it was last turned off, or None."""
    return _state().get("before_off")
