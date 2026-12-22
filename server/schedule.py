"""Night schedule: the panel goes blank (app "off") at the "off" time and gets back what it was showing at the "on" time
(config.json "schedule": {"off": "00:00", "on": "09:00"}; no schedule there, nothing happens).

Each switch happens once per day, at the time or, if the server was down then, when it next runs before the following
switch; so a manual change in between (the panel turned back on at 2am, another app picked) is left alone. At the on time
the panel is only restored if it is still blank, to what it showed before it went off (also when it was turned off by
hand before the off time). An app that has nothing left to show by morning (a tracker whose flight finished in the
night: apps.can_restore) is not brought back; the default app is. State (what to restore, the last switch done) is in
schedule.json in the config directory.
"""
import datetime
import json
import threading
import time
from pathlib import Path

import apps
import config
import panel

OFF_APP = panel.OFF_APP
STATE = config.state_file("schedule.json", old=Path(__file__).parent / "data" / "schedule.json")
CHECK_S = 30


def _load():
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {}


def _save(s):
    STATE.write_text(json.dumps(s))


def _last_switch(now, times):
    """The most recent switch time at or before now: ("off" | "on", its epoch seconds)."""
    today = now.date()
    cands = []
    for day in (today, today - datetime.timedelta(days=1)):
        for kind, at in zip(("off", "on"), times):
            t = datetime.datetime.combine(day, at, tzinfo=now.tzinfo)
            if t <= now:
                cands.append((t, kind))
    t, kind = max(cands)
    return kind, t.timestamp()


def tick(log=print):
    times = config.schedule_times()
    if not times:
        return
    # the times are where the panel is (its time zone), which need not be the Mac's; with none set, the Mac's
    tz = config.timezone() if config.get("timezone") else None
    kind, at = _last_switch(datetime.datetime.now(tz), times)
    s = _load()
    if s.get("done_at", 0) >= at:
        return
    if not s:                      # first run: start from the switch already passed, without acting on it
        _save({"done_at": at})
        return
    cur = panel.panel_app()
    if kind == "off":
        if cur != OFF_APP:
            s["restore"] = cur
            panel.set_panel_app(OFF_APP)
            log(f"Night: panel off (was {cur})")
    else:
        # what it showed before it went off, whether the schedule or a person turned it off (off from the phone at 11pm)
        back = s.pop("restore", None) or panel.before_off()
        if back and back != OFF_APP and cur == OFF_APP:
            if not apps.can_restore(back):
                back = panel.default_app()
            panel.set_panel_app(back)
            log(f"Morning: panel back to {back}")
    s["done_at"] = at
    _save(s)


def start(log=print):
    def run():
        while True:
            try:
                tick(log)
            except Exception as e:     # keep the schedule alive through a bad state file or an app hiccup
                log(f"Night schedule: {type(e).__name__}: {e}")
            time.sleep(CHECK_S)
    threading.Thread(target=run, daemon=True, name="schedule").start()
