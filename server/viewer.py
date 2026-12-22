"""Pixelbricks server: serves scenes to the panel and the phone app, which previews exactly what the panel renders.

  python3 server/viewer.py [--host 127.0.0.1] [--port 8099]

  GET  /                      the phone app (PWA): Preview and Device tabs, plus the tabs plugins add; files in server/web/
  GET  /scene.json[?app=X]    scene for app X (default: the app currently on the panel)
  GET  /stream                Server-Sent Events: the panel's scenes, pushed whenever its picture changes (the only way it gets them)
  GET  /telemetry?...         the panel's health report (and, in the reply, a firmware update when one is published)
  GET  /firmware.sig, .bin    the published firmware (server/firmware.py); the panel checks the signature itself
  GET  /pair?panel=ID         an unpaired panel asking to pair (server/pairing.py; the setup tab enters its code)
  GET  /asset/<id>            an image for `image` nodes (server/lwi.py)
  GET  /frame.png?app=X&t=MS  the scene rendered by the real C++ renderer, MS milliseconds after it was loaded
  GET  /api/apps              app names, which one is on the panel, import errors
  GET  /api/status            device, server and feed health for the Device tab
  GET  /api/tabs              the phone app's plugin tabs and preview panels (plugins/<id>/plugin.json)
  GET  /plugins/<id>/<file>   a plugin's web files
  POST /api/panel {"app": X}  choose the app on the panel (needs the bearer token in ~/.config/pixelbricks/api_token)
  *    /api/...               plugin routes (plugins/<id>/routes.py, see pixelbricks.py)

Apps and plugins live in server/ and in the extra roots of config.json, and hot-reload when edited.
"""
import argparse
import collections
import hmac
import json
import mimetypes
import os
import platform
import re
import secrets
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).parent))
import apps  # noqa: E402
import config  # noqa: E402
import firmware  # noqa: E402
import pixelbricks  # noqa: E402
import lwi  # noqa: E402
import mapdata  # noqa: E402
import pairing  # noqa: E402
import scene as scene_builder  # noqa: E402
from simbin import ensure_sim  # noqa: E402
import schedule  # noqa: E402
from panel import default_app, panel_app, set_panel_app  # noqa: E402  (shared with apps that switch the panel themselves)

ROOT = config.ROOT
SIM = ROOT / "sim"
WEB = Path(__file__).resolve().parent / "web"
TOKEN_FILE = config.DIR / "api_token"
STARTED = time.time()
CONNECTED_WITHIN_S = 15.0   # the panel reports every 5 s; silent for longer than this = not connected
SCENE_TTL_S = 5             # an app's scene is rebuilt this often unless it says otherwise (TTL, see pixelbricks.py)
FPS = 30  # the device loop rate; preview ticks are frames at this rate
POLLED = {"/telemetry", "/pair", "/scene.json", "/api/apps", "/api/status", "/api/setup", "/api/setup/pairing"}
PLUGIN_FILE_TYPES = {".js", ".css", ".html", ".json", ".png", ".svg", ".jpg", ".webp", ".woff2"}

lock = threading.RLock()
frame_lock = threading.Lock()   # serialises preview renders (a subprocess each) without blocking the panel's requests
_ota_logged = {}  # the firmware build last announced in the event log
scenes = {}      # app -> {"at", "sig", "body", "hash", "since"}
frames = {}      # (app, hash, tick) -> PNG bytes


# ---- scenes ------------------------------------------------------------------------------------------------------
def get_scene(app):
    """(scene bytes, content hash) for an app. The hash changes only when the picture does; the last good scene survives a failing app."""
    with lock:
        reg = apps.registry()
        if app not in reg:
            raise KeyError(app)
        sig = apps.signature()
        s = scenes.get(app)
        if s and s["sig"] == sig and time.time() - s["at"] < apps.ttl(app, SCENE_TTL_S):
            return s["body"], s["hash"]
        try:
            sc = reg[app]()
        except config.NotConfigured as e:
            sc = scene_builder.message_scene("Set up needed", str(e))
        except Exception as e:
            if s:
                print(f"app {app} failed ({e}); serving last good scene", file=sys.stderr)
                s["at"] = time.time()  # back off for a full TTL instead of retrying on every request
                return s["body"], s["hash"]
            raise
        h = scene_builder.content_hash(sc)
        changed = not s or h != s["hash"]
        body = json.dumps(sc).encode()
        # `since`: when this picture first appeared. Animations and drifting shapes are relative to it on the panel, so the
        # preview must render at the same offset (not at the page's own clock).
        scenes[app] = {"at": time.time(), "sig": sig, "body": body, "hash": h, "since": time.time() if changed else s["since"]}
        return body, h


def panel_scene():
    return panel_scene_pair()[0]


def panel_scene_pair():
    """(scene bytes stamped with the current time, the key of what is showing) for what the panel should show. The key also
    covers which app it is, so switching apps to an identical-looking scene still counts as a change."""
    with lock:
        app = panel_app()
        try:
            body, h = get_scene(app)
        except KeyError:            # the app is gone (a plugin removed): show the default instead of nothing
            app = default_app()
            body, h = get_scene(app)
        sc = json.loads(body)
        key = f"{app}:{h}"
        sc["now_ms"] = int(time.time() * 1000)   # the panel's countdowns are relative to this
        return json.dumps(sc).encode(), key


def render_frame(app, t_ms):
    body, ver = get_scene(app)   # `ver` here is the content hash
    t_ms = int((time.time() - scenes[app]["since"]) * 1000)  # ignore the page's clock (see get_scene)
    tick = max(0, int(t_ms * FPS / 1000))
    key = (app, ver, tick)
    with frame_lock:
        if key in frames:
            return frames[key]
        binary = ensure_sim()
        out = SIM / "out"
        src = out / f"preview_{abs(hash(app)) % 10**8}_{ver}.json"
        sc = json.loads(body)
        sc["now_ms"] = int(scenes[app]["since"] * 1000)   # time zero of the render = when this version began
        src.write_bytes(json.dumps(sc).encode())
        png = out / f"preview_{abs(hash(app)) % 10**8}_{ver}_{tick}.png"
        subprocess.run([str(binary), str(src), str(png), str(tick)], check=True, capture_output=True)
        data = png.read_bytes()
        png.unlink(missing_ok=True)
        if len(frames) > 400:
            frames.clear()
        frames[key] = data
        return data


# ---- auth --------------------------------------------------------------------------------------------------------
def load_token():
    """Bearer token for state-changing requests. Created on first start; same pattern as the other apps."""
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not TOKEN_FILE.exists():
        TOKEN_FILE.write_text(secrets.token_urlsafe(32) + "\n")
        os.chmod(TOKEN_FILE, 0o600)
    return TOKEN_FILE.read_text().strip()


TOKEN = None  # loaded at start-up


# ---- device telemetry --------------------------------------------------------------------------------------------
RESET_NAMES = {0: "unknown", 1: "power on", 2: "external pin", 3: "software restart", 4: "panic (crash)",
               5: "interrupt watchdog", 6: "task watchdog", 7: "other watchdog", 8: "deep sleep wake", 9: "brownout",
               10: "SDIO", 11: "USB reset", 12: "JTAG reset", 13: "eFuse error", 14: "power glitch", 15: "CPU lock-up"}
device = {"last": 0.0, "ip": None, "reported": {}, "events": collections.deque(maxlen=60), "reboots": 0,
          "was_connected": False, "prev_up": None}
counters = {"panel_polls": 0, "frames": 0, "streams": 0, "pushes": 0}
stream_epoch = 0   # raised to close the panel's open streams (it was told to forget this Mac, and restarts)


def log_event(text):
    with lock:
        device["events"].appendleft({"t": time.time(), "text": text})


def invalidate(app):
    with lock:
        scenes.pop(app, None)


pixelbricks._hooks.update(log=log_event, invalidate=invalidate)


def _int(q, key):
    try:
        return int(q[key][0])
    except (KeyError, ValueError, IndexError):
        return None


def record_telemetry(q, ip, report=True):
    """The panel reports its own stats to /telemetry every few seconds; remember the latest report."""
    with lock:
        counters["panel_polls"] += 1
        now = time.time()
        if now - device["last"] > CONNECTED_WITHIN_S and not device["was_connected"]:
            log_event(f"Panel connected from {ip}")
        device.update(last=now, ip=ip, was_connected=True)
        if "up" not in q:  # a request without the report
            return
        rep = {k: _int(q, k) for k in ("up", "rssi", "heap", "hmax", "psram", "sv", "ok", "fail", "rst", "br", "brmax", "hz", "st", "ld", "sh", "lat", "tmin", "tmax", "rd", "late", "frames")}
        rep["fw"] = (q.get("fw") or [""])[0][:40]
        rep["md5"] = (q.get("md5") or [""])[0][:32]   # of the firmware it runs (firmware.py compares it with the published one)
        rep["id"] = (q.get("id") or [""])[0][:12]     # the panel's own id (the end of its MAC address)
        if rep["id"]:
            pairing.paired(rep["id"], ip)
        if not report:      # opening the live stream says only who it is and its uptime: keep the last full report, and
            return          # leave a restart for the next report, which says why
        rep["rst_name"] = RESET_NAMES.get(rep["rst"], str(rep["rst"]))
        prev = device["prev_up"]
        if rep["up"] is not None:
            if prev is not None and rep["up"] < prev - 2:
                device["reboots"] += 1
                log_event(f"Panel restarted ({rep['rst_name']})")
            elif prev is None and rep["up"] < 30:
                log_event(f"Panel booted ({rep['rst_name']})")
            device["prev_up"] = rep["up"]
        device["reported"] = rep


def drop_panel():
    """The panel was told to forget this Mac: it restarts, so stop counting it (and its still-open stream) as connected."""
    global stream_epoch
    with lock:
        stream_epoch += 1
        device.update(last=0, was_connected=False)


def rebuild_map():
    try:
        mapdata.build(log_event)
    except Exception as e:
        log_event(f"Weather map not rebuilt: {e}")


def monitor():
    """Logs the moment the panel stops answering (nobody has to be looking at the page for it to be noticed)."""
    while True:
        time.sleep(3)
        with lock:
            if device["was_connected"] and time.time() - device["last"] > CONNECTED_WITHIN_S:
                device["was_connected"] = False
                log_event("Panel stopped responding")


def status():
    feeds = apps.status_rows()      # outside the lock: a plugin's status may take a moment
    with lock:
        now = time.time()
        last = device["last"]
        rep = dict(device["reported"])
        if "br" in rep:
            rep["br_max"] = 64  # MAX_BRIGHTNESS in firmware/include/config.h
        return {
            "device": {"connected": bool(last) and now - last <= CONNECTED_WITHIN_S,
                       "last_seen_s": round(now - last, 1) if last else None, "ip": device["ip"], "reported": rep,
                       "reboots_seen": device["reboots"],
                       "events": [{"ago_s": round(now - e["t"]), "text": e["text"]} for e in device["events"]]},
            "panel": {"app": panel_app()},
            "server": {"uptime_s": round(now - STARTED), "python": platform.python_version(), "apps": len(apps.registry())},
            "feeds": feeds,
            "requests": dict(counters),
        }


def tabs():
    """The phone app's plugin parts, in tab order: {id, title, order, html, preview_html, scripts, styles} with URLs."""
    out = []
    for pid, (_, m) in apps.plugins().items():
        url = lambda f: f"/plugins/{pid}/{f}"
        out.append({"id": pid, "title": m.get("title", pid), "order": m.get("order", 50),
                    "html": url(m["html"]) if m.get("html") else None,
                    "preview_html": url(m["preview_html"]) if m.get("preview_html") else None,
                    "scripts": [url(f) for f in m.get("scripts", [])], "styles": [url(f) for f in m.get("styles", [])]})
    return sorted(out, key=lambda t: (t["order"], t["id"]))


# ---- http --------------------------------------------------------------------------------------------------------
STATIC = {"/": "index.html", "/index.html": "index.html", "/app.js": "app.js", "/styles.css": "styles.css",
          "/sw.js": "sw.js", "/manifest.webmanifest": "manifest.webmanifest",
          "/wasmview.js": "wasmview.js", "/sim/": "sim/index.html", "/sim/pixelbricks.js": "sim/pixelbricks.js", "/sim/pixelbricks.wasm": "sim/pixelbricks.wasm"}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"   # keep-alive: the panel reuses one connection instead of opening a new one per report
    _quiet = False

    def _send(self, code, body, ctype="application/json", cache="no-store", headers=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _file(self, base, rel, cache="no-cache"):
        path = (base / rel).resolve()
        if base.resolve() not in path.parents or not path.is_file():  # no path escapes
            return self.send_error(404)
        ctype = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        if rel.endswith(".webmanifest"):
            ctype = "application/manifest+json"
        self._send(200, path.read_bytes(), ctype + ("; charset=utf-8" if ctype.startswith("text/") or "javascript" in ctype else ""),
                   cache=cache)

    def _plugin_file(self, path):
        """/plugins/<id>/<file>: a plugin's web files (never its Python)."""
        parts = path.split("/", 3)
        if len(parts) < 4 or Path(parts[3]).suffix not in PLUGIN_FILE_TYPES:
            return self.send_error(404)
        found = apps.plugins().get(parts[2])
        if not found:
            return self.send_error(404)
        self._file(found[0], parts[3])

    def _stream(self, q):
        """Server-Sent Events: keep the connection open and write a scene whenever the panel's picture changes."""
        viewer = bool(q.get("viewer"))   # a browser watching (the phone app's preview): it is not the panel, so it leaves the device status alone
        if not viewer:
            record_telemetry(q, self.client_address[0], report=False)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        if not viewer:
            with lock:
                counters["streams"] += 1
            log_event("Panel opened its live stream")
        last_ver, last_write = None, time.time()
        epoch = stream_epoch
        try:
            while viewer or epoch == stream_epoch:
                body, key = panel_scene_pair()
                now = time.time()
                if key != last_ver:
                    self.wfile.write(b"event: scene\ndata: " + body + b"\n\n")
                    self.wfile.flush()
                    last_ver, last_write = key, now
                    with lock:
                        counters["pushes"] += 1
                elif now - last_write > 10:
                    self.wfile.write(b": keepalive\n\n")   # also lets the panel notice a dead connection
                    self.wfile.flush()
                    last_write = now
                if not viewer:
                    with lock:
                        device["last"] = now   # an open stream counts as the panel being connected
                time.sleep(0.1)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            if not viewer:
                with lock:
                    counters["streams"] -= 1
                    left = counters["streams"]
                if not left:        # a dead stream from before a restart is only noticed later, when a new one is open
                    log_event("Panel's live stream closed")

    def _authorized(self):
        auth = self.headers.get("Authorization", "")
        return auth.startswith("Bearer ") and hmac.compare_digest(auth[7:].strip(), TOKEN)

    def _route(self, method, u, q):
        """A plugin route for this request, answered; False if no plugin has one."""
        for r in apps.routes():
            m = r.pattern.match(u.path) if r.method == method else None
            if not m:
                continue
            self._quiet = r.quiet
            try:
                if r.auth and not self._authorized():
                    raise pixelbricks.HttpError(401, "token required")
                out = r.fn(pixelbricks.Request(self, method, u.path, {k: v[0] for k, v in q.items()}, m))
                if isinstance(out, pixelbricks.Response):
                    self._send(out.code, out.body, out.ctype, out.cache, out.headers)
                else:
                    self._send(200, json.dumps(out).encode())
            except pixelbricks.HttpError as e:
                self._send(e.code, json.dumps({"error": e.message}).encode())
            except Exception as e:      # keep serving; the failure goes to the log
                self.log_error("%s %s failed: %s", method, u.path, e)
                self._send(500, json.dumps({"error": "failed"}).encode())
            return True
        return False

    def do_GET(self):
        self._quiet = False    # the handler object is reused for each request on a kept-alive connection
        u = urlparse(self.path)
        q = parse_qs(u.query)
        app = (q.get("app") or [None])[0] or panel_app()
        try:
            if u.path == "/stream":
                return self._stream(q)
            if u.path in STATIC:
                rel = STATIC[u.path]
                # the browser renderer built with a private font set (sim/fonts.sh) lives in that extra root's web/
                base = next((d / "web" for d in config.extra_dirs() if rel.startswith("sim/pixelbricks.")
                             and (d / "web" / rel).is_file()), WEB)
                self._file(base, rel)
            elif u.path.startswith("/icons/") and u.path.endswith(".png"):
                self._file(WEB, u.path.lstrip("/"))
            elif u.path.startswith("/plugins/"):
                self._plugin_file(u.path)
            elif u.path.startswith("/asset/"):  # images the panel fetches for `image` nodes (LWI1 blobs)
                f = lwi.asset_path(u.path[len("/asset/"):])
                if f is None:
                    return self.send_error(404)
                self._send(200, f.read_bytes(), "application/octet-stream", cache="public, max-age=3600")
            elif u.path == "/api/apps":
                reg = apps.registry()
                self._send(200, json.dumps({"apps": sorted(reg), "titles": apps.titles(), "settings": sorted(apps.settings()), "panel": panel_app(), "errors": apps.errors}).encode())
            elif u.path == "/api/status":
                self._quiet = True
                self._send(200, json.dumps(status()).encode())
            elif u.path == "/api/tabs":
                self._send(200, json.dumps({"tabs": tabs()}).encode())
            elif u.path == "/scene.json":
                if q.get("app"):          # per-app preview from the browser
                    sc = json.loads(get_scene(app)[0])   # (the PNG renderer sets its own time zero from when the picture began)
                    sc["now_ms"] = int(time.time() * 1000)   # the browser's live renderer needs the server clock for countdowns
                    self._send(200, json.dumps(sc).encode())
                else:                     # what is on the panel right now
                    self._send(200, panel_scene())
            elif u.path == "/telemetry":      # the panel's health report; carries no scene
                record_telemetry(q, self.client_address[0])
                panel_id = (q.get("id") or [""])[0][:12]
                # only firmware that reports its id (the pairing firmware) is offered builds: an older panel is left alone
                target = firmware.update_for((q.get("md5") or [""])[0]) if panel_id else None
                cmd = pairing.take_command(panel_id) if panel_id else None
                answer = {}
                if target:                    # a newer build is published: the panel fetches /firmware.bin and restarts
                    if _ota_logged.get("target") != target:
                        _ota_logged["target"] = target
                        log_event(f"Firmware update offered to the panel ({target[:8]})")
                    answer["md5"] = target
                if cmd:                       # from the Setup page: restart, or forget this Mac (and the Wi-Fi)
                    log_event(f"Sent '{cmd}' to panel {panel_id}")
                    if cmd.startswith("forget"):
                        drop_panel()
                    answer["cmd"] = cmd
                if answer:
                    self._send(200, json.dumps(answer).encode())
                else:
                    self._send(204, b"")
            elif u.path == "/firmware.sig":
                if not firmware.offered():
                    return self.send_error(404)
                self._send(200, firmware.signature(), "application/octet-stream")
            elif u.path == "/firmware.bin":
                if not firmware.offered():
                    return self.send_error(404)
                data, md5 = firmware.binary()
                self._send(200, data, "application/octet-stream", headers={"x-MD5": md5})   # the panel's updater checks against this
            elif u.path == "/frame.png":
                self._quiet = True
                with lock:
                    counters["frames"] += 1
                self._send(200, render_frame(app, int((q.get("t") or ["0"])[0])), "image/png")
            elif not self._route("GET", u, q):
                self.send_error(404)
        except KeyError:
            self.send_error(404, "unknown app")
        except Exception as e:  # keep serving; the failure goes to the log
            self.log_error("request failed: %s", e)
            self.send_error(502, "failed")

    def _body(self):
        n = int(self.headers.get("Content-Length", 0))
        if n > 200_000:
            raise ValueError("body too large")
        return json.loads(self.rfile.read(n) or b"{}")

    def do_POST(self):
        self._quiet = False    # the handler object is reused for each request on a kept-alive connection
        u = urlparse(self.path)
        if u.path != "/api/panel":
            if not self._route("POST", u, parse_qs(u.query)):
                self.send_error(404)
            return
        if not self._authorized():
            return self.send_error(401, "token required")
        try:
            name = self._body().get("app")
            if name not in apps.registry():
                return self.send_error(404, "unknown app")
            set_panel_app(name)
            log_event(f"Panel app set to {name}")
            self._send(200, b'{"ok":true}')
        except Exception as e:
            self.log_error("panel change failed: %s", e)
            self.send_error(400, "bad request")

    def do_PUT(self):
        self._quiet = False    # the handler object is reused for each request on a kept-alive connection
        u = urlparse(self.path)
        if not self._route("PUT", u, parse_qs(u.query)):
            self.send_error(404)

    def do_DELETE(self):
        self._quiet = False    # the handler object is reused for each request on a kept-alive connection
        u = urlparse(self.path)
        if not self._route("DELETE", u, parse_qs(u.query)):
            self.send_error(404)

    def log_request(self, code="-", size="-"):
        # what the panel and the preview ask every few seconds: a line each would grow the log by megabytes a day, so
        # they are logged only when they fail
        if str(int(code) if code != "-" else code) in ("200", "204") and urlparse(self.path).path in POLLED:
            return
        super().log_request(code, size)

    def log_message(self, fmt, *args):  # keep the log readable: skip what is polled every second or so
        if self._quiet:
            return
        # the Setup page asks for the phone link's QR code with the API token in the address: never write it to the log
        args = tuple(re.sub(r"(?i)(token(?:=|%3d))[\w-]+", r"\1(hidden)", a) if isinstance(a, str) else a for a in args)
        super().log_message(fmt, *args)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8099)
    ap.add_argument("--host", default="127.0.0.1")
    a = ap.parse_args()
    TOKEN = load_token()
    pairing.ensure_key()
    pairing.advertise(a.port, log_event)   # panels find the server over mDNS (_pixelbricks._tcp)
    threading.Thread(target=monitor, daemon=True).start()

    def schedule_log(text):
        print(text, flush=True)
        log_event(text)
    if mapdata.outdated():          # built by an older version: again, in the background
        threading.Thread(target=rebuild_map, daemon=True).start()
    schedule.start(schedule_log)   # the night schedule (config.json "schedule"), if there is one
    print(f"pixelbricks server on http://{a.host}:{a.port}/  (token in {TOKEN_FILE})")
    ThreadingHTTPServer((a.host, a.port), Handler).serve_forever()
