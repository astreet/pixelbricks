"""What plugins can use from the server. A plugin is any of:

  apps/<name>.py        APPS = {"name": fn}        fn() -> scene dict (server/scene.py); "name/variant" for variants
                        TTL = {"name": seconds}     optional: rebuild the scene this often (default 5 s)
                        CAN_RESTORE = {"name": fn}  optional: fn() -> False when the night schedule should not bring the
                                                    app back in the morning (it has nothing left to show)
                        STATUS = {"label": fn}      optional: rows for the phone app's Device tab, see below
  plugins/<id>/routes.py ROUTES, STATUS            HTTP endpoints for a tab (see Route)
  plugins/<id>/plugin.json                         a phone-app tab or a panel under the preview (docs/PLUGINS.md)
  lib/<module>.py                                  helpers the above import (extra roots only; hot-reloaded)

They live in server/ itself (the public apps) and in the extra roots listed in config.json "extra". Everything here
reloads when its file changes, without restarting the server.

A STATUS function returns a list of rows, {"label": str, "state": "good" | "warn" | "bad" | None, "text": str}.
"""
import json

_hooks = {"log": print, "invalidate": lambda app: None}


USER_AGENT = "pixelbricks/0.1"


def get_json(url, headers=None, timeout=10):
    """GET url and parse its JSON, for routes that ask a web service: None when it answers 404, HttpError(502) when it
    cannot answer (so the phone app shows why)."""
    import urllib.error
    import urllib.parse
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    host = urllib.parse.urlparse(url).hostname
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise HttpError(502, f"{host} answered {e.code}")
    except (OSError, ValueError) as e:
        raise HttpError(502, f"{host}: {e}")


def log_event(text):
    """Add a line to the Device tab's event log."""
    _hooks["log"](text)


def invalidate(app):
    """Rebuild app's scene on the next request instead of waiting for its cache to expire (after its data changed)."""
    _hooks["invalidate"](app)


class HttpError(Exception):
    """Raise from a route to answer with this status and {"error": message}."""

    def __init__(self, code, message=""):
        super().__init__(message)
        self.code, self.message = code, message


class Response:
    """A route's answer when it is not JSON: bytes with a content type (and cache policy)."""

    def __init__(self, body, ctype="application/octet-stream", code=200, cache="no-store", headers=None):
        self.body, self.ctype, self.code, self.cache, self.headers = body, ctype, code, cache, headers or {}


class Route:
    """One endpoint: Route("GET", r"^/api/thing/([a-z]+)$", fn). fn(req) returns a dict or list (sent as JSON), a
    Response, or raises HttpError. auth (default: every method but GET) requires the API token; quiet keeps the request
    out of the server log (for things polled every second)."""

    def __init__(self, method, pattern, fn, auth=None, quiet=False):
        import re
        self.method, self.pattern, self.fn = method, re.compile(pattern), fn
        self.auth = method != "GET" if auth is None else auth
        self.quiet = quiet


class Request:
    """What a route gets: method, path, query (first value of each parameter), match (the pattern's groups), ip,
    headers, and the body through json() or raw()."""

    def __init__(self, handler, method, path, query, match):
        self._h = handler
        self.method, self.path, self.query, self.match = method, path, query, match
        self.ip = handler.client_address[0]
        self.headers = handler.headers

    def raw(self, limit=200_000):
        n = int(self.headers.get("Content-Length", 0))
        if n > limit:
            raise HttpError(413, "too large")
        return self._h.rfile.read(n)

    def json(self, limit=200_000):
        try:
            return json.loads(self.raw(limit) or b"{}")
        except ValueError:
            raise HttpError(400, "body is not JSON")
