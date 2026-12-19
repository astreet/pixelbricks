"""The hello tab's server half: read and bump the counter the hello app shows."""
import pathlib

import pixelbricks
from pixelbricks import Route

COUNT = pathlib.Path(__file__).resolve().parents[2] / "apps" / ".hello_count"


def _count():
    return int(COUNT.read_text()) if COUNT.exists() else 0


def get(req):
    return {"count": _count()}


def bump(req):
    n = _count() + 1
    COUNT.write_text(str(n))
    pixelbricks.invalidate("hello")          # show the new count now, not at the next rebuild
    pixelbricks.log_event(f"Hello tapped ({n})")
    return {"count": n}


ROUTES = [
    Route("GET", r"^/api/hello$", get),
    Route("POST", r"^/api/hello$", bump),    # POST needs the API token (the shell asks for it once)
]


def status():
    return [{"label": "Hello", "state": "good", "text": f"tapped {_count()} times"}]


STATUS = {"Hello": status}   # a row in the Device tab's Feeds card
