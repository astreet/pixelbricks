"""FlightAware AeroAPI: flight schedules, status, filed routes and positions, for the flight tracker and the radar's routes.

Optional. Needs a key (https://www.flightaware.com/aeroapi/portal: the Personal tier has no monthly fee and includes a
few dollars of calls a month), saved from the app's settings as ~/.config/pixelbricks/aeroapi_key. Every call is charged, so
each is counted against a monthly spending cap (config "aeroapi": {"monthly_usd": 5}, default 5): past it, calls stop
until the next month instead of running up a bill.
"""
import json
import threading
import time
import urllib.error
import urllib.request

import config

KEY_FILE = config.DIR / "aeroapi_key"
USAGE_FILE = config.state_file("aeroapi_usage.json")
BASE = "https://aeroapi.flightaware.com/aeroapi"
COST = {"flights": 0.005, "position": 0.010, "track": 0.012, "route": 0.010}   # per call, FlightAware's price list
DEFAULT_MONTHLY_USD = 5.0
_lock = threading.Lock()


class Unavailable(Exception):
    """FlightAware could not be asked: no key, the month's budget is spent, or it did not answer."""


def available():
    return KEY_FILE.exists()


def usage():
    """{"month", "usd", "calls", "cap"} for this month."""
    month = time.strftime("%Y-%m")
    try:
        u = json.loads(USAGE_FILE.read_text())
    except (OSError, ValueError):
        u = {}
    if u.get("month") != month:
        u = {"month": month, "usd": 0.0, "calls": 0}
    u["cap"] = float(config.section("aeroapi").get("monthly_usd", DEFAULT_MONTHLY_USD))
    return u


def _spend(kind):
    with _lock:
        u = usage()
        cost = COST[kind]
        if u["usd"] + cost > u["cap"]:
            return False
        u["usd"], u["calls"] = round(u["usd"] + cost, 4), u["calls"] + 1
        USAGE_FILE.parent.mkdir(parents=True, exist_ok=True)
        USAGE_FILE.write_text(json.dumps({k: u[k] for k in ("month", "usd", "calls")}))
    return True


def get(path, kind):
    """GET an AeroAPI path ("/flights/BA117"), counted as a call of `kind` (see COST). None when FlightAware answers
    404. Raises Unavailable."""
    if not available():
        raise Unavailable("no FlightAware key (the app's settings)")
    if not _spend(kind):
        raise Unavailable("this month's FlightAware budget is used up")
    req = urllib.request.Request(BASE + path, headers={"x-apikey": KEY_FILE.read_text().strip(),
                                                        "User-Agent": "pixelbricks/0.1"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise Unavailable(f"FlightAware answered {e.code}")
    except (OSError, ValueError) as e:
        raise Unavailable(f"FlightAware: {type(e).__name__}")
