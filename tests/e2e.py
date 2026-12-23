#!/usr/bin/env python3
"""End-to-end test: a fresh install of this tree, and a fake panel that does what a real one does.

    python3 tests/e2e.py                  test this checkout
    python3 tests/e2e.py --tree DIR       test another tree (e.g. a public export)
    python3 tests/e2e.py --public         also check the public tree's exact app and tab lists
    python3 tests/e2e.py --no-service     run the server directly instead of as a login item (CI)
    python3 tests/e2e.py --firmware       also build the firmware from the copy (PlatformIO; slow the first time)
    python3 tests/e2e.py --keep           leave the temporary copy and home folder for a look afterwards
    python3 tests/e2e.py --with-private   (a private checkout) also load its private/ folder and render its apps

Nothing it does touches your own installation: the tree is copied to a temporary folder, installed with a temporary
HOME (its own settings, token and signing key) on a spare port, under its own launchd label, and removed afterwards.
It needs the network (the simulator's libraries and the place search the first time).

What it checks, in the order a new owner meets it:
  install     install.sh on a clean HOME; the server answers
  web         the phone app's files, the browser renderer
  apps        the app list (and, --public, nothing private in it); every app's scene renders in the simulator
  setup       a US location sets Fahrenheit, a 12-hour clock and miles
  discovery   the server is advertised over mDNS with the fingerprint of its key
  pairing     a wrong code is refused by the panel's check, the right one gives the key, signed for this panel
  stream      the panel's live stream sends a scene, and a new one when the app changes
  telemetry   reports make the panel connected; Setup commands reach it once
  ota         a published build is offered, downloads with a matching MD5, and its signature verifies with the key
              the panel learned when pairing; nothing is offered without a signature
  plugins     your own folder (config "extra"): its app and tab appear without a restart, and edits are live
  screens     the panel's own setup screens render, and their QR codes read (macOS's detector)
  renderer    the simulator's renderer checks (sim/test_golden.sh)
"""
import argparse
import base64
import hashlib
import hmac
import json
import re
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
PANEL_ID = "e2e0a1"
results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail and not ok else ""), flush=True)
    return ok


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Server:
    def __init__(self, port, token=None):
        self.base, self.token = f"http://127.0.0.1:{port}", token

    def req(self, path, method="GET", body=None, auth=False, raw=False, timeout=15):
        headers = {"Content-Type": "application/json"}
        if auth:
            headers["Authorization"] = "Bearer " + self.token
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(r, timeout=timeout) as resp:
                b = resp.read()
                return resp.status, (b if raw else (json.loads(b) if b else None)), dict(resp.headers)
        except urllib.error.HTTPError as e:
            b = e.read()
            try:
                return e.code, json.loads(b), {}
            except ValueError:
                return e.code, b, {}


def copy_tree(src, dst):
    """The tracked files (or everything, without a git repo), plus the simulator's downloaded libraries if present."""
    try:
        files = subprocess.run(["git", "ls-files", "-z"], cwd=src, capture_output=True, check=True).stdout.decode().split("\0")
        files += subprocess.run(["git", "ls-files", "-z", "--others", "--exclude-standard"], cwd=src, capture_output=True,
                                check=True).stdout.decode().split("\0")
    except (subprocess.CalledProcessError, FileNotFoundError):
        files = [str(p.relative_to(src)) for p in src.rglob("*") if p.is_file() and ".git" not in p.parts]
    for f in filter(None, files):
        s = src / f
        if s.is_file() and not f.startswith(("server/data/", "logs/")):
            (dst / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(s, dst / f)
    if (src / "sim" / "vendor").is_dir():
        shutil.copytree(src / "sim" / "vendor", dst / "sim" / "vendor", symlinks=True)


def fingerprint(pem):
    der = base64.b64decode("".join(l for l in pem.splitlines() if l and not l.startswith("-----")))
    return hashlib.sha256(der).hexdigest()[:16]


def mdns_ids(port, service, wait=6):
    """TXT ids of the instances of `service` on this port (dns-sd: browse, then look each one up)."""
    b = subprocess.Popen(["dns-sd", "-B", service, "local"], stdout=subprocess.PIPE, text=True)
    time.sleep(wait / 2)
    b.terminate()
    names = []
    for line in b.communicate()[0].splitlines():
        parts = line.split(None, 6)
        if len(parts) == 7 and parts[1] == "Add":
            names.append(parts[6].strip())
    ids = []
    for n in set(names):
        lk = subprocess.Popen(["dns-sd", "-L", n, service, "local"], stdout=subprocess.PIPE, text=True)
        time.sleep(1.5)
        lk.terminate()
        out = lk.communicate()[0]
        if f":{port} " in out or f":{port}\n" in out or out.rstrip().endswith(f":{port}"):
            ids += [w[3:] for w in out.replace("\n", " ").split() if w.startswith("id=")]
    return ids


def read_scene_events(base, path, n, timeout=20, during=None):
    """The first n scenes the live stream sends (calling during() after the first)."""
    import http.client
    host, port = base[len("http://"):].split(":")
    c = http.client.HTTPConnection(host, int(port), timeout=timeout)
    c.request("GET", path)
    r = c.getresponse()
    scenes, buf, end = [], b"", time.time() + timeout
    while len(scenes) < n and time.time() < end:
        chunk = r.fp.readline()
        if not chunk:
            break
        if chunk.startswith(b"data: "):
            scenes.append(json.loads(chunk[6:]))
            if len(scenes) == 1 and during:
                during()
    c.close()
    return scenes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tree", type=Path, default=HERE.parent)
    ap.add_argument("--public", action="store_true")
    ap.add_argument("--no-service", action="store_true")
    ap.add_argument("--firmware", action="store_true")
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--with-private", action="store_true")
    a = ap.parse_args()

    tmp = Path(tempfile.mkdtemp(prefix="pixelbricks-e2e-"))
    tree, home = tmp / "tree", tmp / "home"
    home.mkdir()
    port = free_port()
    label = f"test.pixelbricks.e2e.{os.getpid()}"
    # the Mac's clock zone is set far from the US location chosen below, as when the two differ (nothing may rely on it)
    env = {**os.environ, "HOME": str(home), "TZ": "Pacific/Kiritimati"}
    server_proc = None
    print(f"tree {a.tree} -> {tree}; HOME {home}; port {port}", flush=True)
    try:
        copy_tree(a.tree.resolve(), tree)

        # ---- install --------------------------------------------------------------------------------------------
        args = ["zsh", str(tree / "install.sh"), "--port", str(port), "--label", label, "--no-open"]
        if a.no_service:
            args.append("--no-service")
        r = subprocess.run(args, env=env, capture_output=True, text=True, timeout=900)
        if not check("install: install.sh on a clean HOME", r.returncode == 0, (r.stdout + r.stderr)[-600:]):
            return 1
        conf = home / ".config" / "pixelbricks"
        check("install: token and signing key made, owner-only",
              all((conf / f).is_file() and (conf / f).stat().st_mode & 0o077 == 0 for f in ("api_token", "ota_key.pem")))
        if a.no_service:
            py = "/usr/bin/python3" if not (tree / ".venv").is_dir() else str(tree / ".venv/bin/python3")
            server_proc = subprocess.Popen([py, str(tree / "server/viewer.py"), "--port", str(port)], env=env, cwd=tree,
                                           stdout=open(tmp / "server.log", "w"), stderr=subprocess.STDOUT)
        srv = Server(port, (conf / "api_token").read_text().strip())
        up = False
        for _ in range(60):
            try:
                up = srv.req("/api/apps")[0] == 200
                if up:
                    break
            except OSError:
                pass
            time.sleep(0.5)
        if not check("install: the server answers", up):
            return 1

        # ---- web ------------------------------------------------------------------------------------------------
        for path in ("/", "/app.js", "/sw.js", "/sim/pixelbricks.js"):
            check(f"web: {path}", srv.req(path, raw=True)[0] == 200)
        code, wasm, _ = srv.req("/sim/pixelbricks.wasm", raw=True)
        check("web: browser renderer", code == 200 and wasm[:4] == b"\0asm", f"{code}, {len(wasm or b'')} bytes")

        # ---- apps -----------------------------------------------------------------------------------------------
        code, d, _ = srv.req("/api/apps")
        apps = d["apps"]
        check("apps: no load errors", not d["errors"], str(d["errors"]))
        first = srv.req("/scene.json")[1]
        words = " ".join(n.get("text", "") for n in first.get("nodes", []))
        check("first screen: weather, asking for the location", srv.req("/api/status")[1]["panel"]["app"] == "weather"
              and "location" in words.lower(), words[:200])
        check("apps: no made-up warning screens in a normal install", not any("/sim-" in a for a in apps), str(apps))
        check("apps: the flight apps have their display names",
              d.get("titles", {}).get("planes") == "flight radar" and d["titles"].get("flight") == "flight tracker", str(d.get("titles")))
        words = " ".join(n.get("text", "") for n in srv.req("/scene.json?app=flight")[1].get("nodes", []))
        check("flight tracker: says on the panel that the API key is missing", "No API key" in words, words[:120])
        check("apps: the public apps are there", {"weather", "planes", "flight", "off"} <= set(apps), str(apps))
        check("apps: the demo screens are not listed", not any(a.startswith("demo") for a in apps), str(apps))
        check("apps: the example app is not (examples load only when added to config)", "hello" not in apps)
        tabs = [t["id"] for t in srv.req("/api/tabs")[1]["tabs"]]
        check("web: tabs include setup and the flight controls", {"setup", "flight"} <= set(tabs), str(tabs))
        if a.public:
            check("apps: nothing private (public tree)", not [x for x in apps if x.split("/")[0] in
                                                               ("tube", "flights", "tracker", "photo", "atc")], str(apps))
            check("web: only the public tabs (public tree)", sorted(tabs) == ["flight", "planes", "setup", "weather"], str(tabs))
        sim = tree / "sim" / "out" / "sim"
        for app in apps:
            code, sc, _ = srv.req(f"/scene.json?app={urllib.request.quote(app)}")
            f = tmp / "scene.json"
            f.write_text(json.dumps(sc) if isinstance(sc, dict) else "")
            rr = subprocess.run([str(sim), str(f), str(tmp / "scene.png"), "30"], capture_output=True, text=True)
            check(f"apps: {app} renders", code == 200 and isinstance(sc, dict) and "nodes" in sc and rr.returncode == 0,
                  f"{code} {rr.stderr.strip()[:200]}")

        # ---- setup ----------------------------------------------------------------------------------------------
        code, d, _ = srv.req("/api/setup/places?q=Charlottesville", auth=True)
        place = next((p for p in (d or {}).get("places", []) if p.get("country") == "US"), None)
        check("setup: place search finds a US place", code == 200 and place, str(d)[:200])
        found = (srv.req("/api/setup/places?q=" + urllib.request.quote("1600 Pennsylvania Avenue NW, Washington, DC"),
                         auth=True, timeout=60)[1] or {}).get("places", [])
        check("setup: no result is listed twice", len({p["name"] for p in found}) == len(found), str([p["name"] for p in found]))
        check("setup: a street address finds its spot, with a time zone",
              found and abs(found[0]["lat"] - 38.898) < 0.01 and found[0]["timezone"] == "America/New_York", str(found[:1]))
        if place:
            code, _, _ = srv.req("/api/setup", "POST", {"home": {k: place[k] for k in ("lat", "lon", "name", "country")},
                                                        "timezone": place["timezone"]}, auth=True)
            u = srv.req("/api/setup", auth=True)[1].get("units")
            check("setup: a US location sets F, 12-hour clock, miles", code == 200 and u == {"temp": "F", "clock": "12h", "distance": "mi"}, str(u))
        if place:
            time.sleep(6)                   # past the 5 s cache of the "set the location" notice
            code, sc, _ = srv.req("/scene.json?app=weather/chart", timeout=40)
            words = [n.get("text") for n in sc.get("nodes", [])]
            check("rain chart: has data with the Mac's clock in another zone",
                  code == 200 and "RAIN NEXT 2H" in words and "No data" not in words, str(words))

            rivers = tree / "server/data/map/rivers.json"
            for _ in range(180):            # built in the background after the location was saved (a download the first time)
                if rivers.exists():
                    break
                time.sleep(1)
            r = json.loads(rivers.read_text()) if rivers.exists() else {}
            check("map: a river far from home (27 km off Charlottesville) is left out", r.get("ways") == [] and r.get("rules"),
                  str(r)[:200])

            def radar_frames(wait_s=60, not_in=()):
                for _ in range(wait_s):
                    sc = srv.req("/scene.json?app=weather", timeout=40)[1]
                    ids = {n["asset"] for n in sc.get("nodes", []) if n.get("type") == "image"}
                    if ids and not ids & set(not_in):
                        return ids
                    time.sleep(1)
                return set()

            before = radar_frames()
            srv.req("/api/setup", "POST", {"home": {"lat": 47.651, "lon": -122.3501, "name": "Fremont", "country": "US"},
                                           "timezone": "America/Los_Angeles"}, auth=True)
            sets = []                       # every different set of radar pictures the panel is given after the move
            for _ in range(180):
                sc = srv.req("/scene.json?app=weather", timeout=40)[1]
                ids = frozenset(n["asset"] for n in sc.get("nodes", []) if n.get("type") == "image")
                if ids and ids != before and (not sets or ids != sets[-1]):
                    sets.append(ids)
                    since = 0
                elif sets:
                    since += 1
                    if since > 10:
                        break
                time.sleep(0.5)
            check("location change: the radar is redrawn for the new place, all at once",
                  len(before) >= 12 and len(sets) == 1 and len(sets[0]) >= 12 and not sets[0] & before,
                  f"{len(before)} frames before; after the move, sets of {[len(x) for x in sets]}")
            for _ in range(60):
                w = json.loads((tree / "server/data/map/water.json").read_text())
                if w.get("centre", [0])[0] == 47.651:
                    break
                time.sleep(1)

            def inside(lat, lon, ring):
                hit = False
                for (a1, o1), (a2, o2) in zip(ring, ring[1:] + ring[:1]):
                    if (a1 > lat) != (a2 > lat) and lon < o1 + (lat - a1) / (a2 - a1) * (o2 - o1):
                        hit = not hit
                return hit

            def wet(lat, lon):
                return any(inside(lat, lon, p["outer"]) and not any(inside(lat, lon, h) for h in p["holes"]) for p in w["polygons"])

            check("map: Fremont has Puget Sound, Lake Washington and Lake Sammamish; downtown is dry",
                  wet(47.65, -122.45) and wet(47.62, -122.255) and wet(47.60, -122.087) and not wet(47.6097, -122.3331),
                  f"{len(w.get('polygons', []))} pieces")
            srv.req("/api/setup", "POST", {"home": {k: place[k] for k in ("lat", "lon", "name", "country")},
                                           "timezone": place["timezone"]}, auth=True)     # back, for what follows
        check("setup: changing needs the token", srv.req("/api/setup", "POST", {"units": None})[0] == 401)

        # ---- discovery ------------------------------------------------------------------------------------------
        server_id = srv.req("/api/setup", auth=True)[1]["server_id"]
        ids = mdns_ids(port, "_pixelbricks._tcp")
        check("discovery: advertised as _pixelbricks._tcp with its id", server_id in ids, f"want {server_id}, saw {ids}")
        check("discovery: also under the old name, for panels flashed before the rename",
              server_id in mdns_ids(port, "_ledwall._tcp"))

        # ---- pairing --------------------------------------------------------------------------------------------
        q = f"/pair?panel={PANEL_ID}&name=Pixelbricks-E2E&fails="
        check("pairing: an unpaired panel asking gets no answer yet", srv.req(q + "0", raw=True)[0] == 204)
        waiting = [p for p in srv.req("/api/setup", auth=True)[1]["panels"] if p["id"] == PANEL_ID and p["waiting"]]
        check("pairing: the Setup page lists it as waiting", waiting)
        check("pairing: entering a code needs the token", srv.req("/api/setup/pair", "POST", {"panel": PANEL_ID, "code": "111111"})[0] == 401)
        srv.req("/api/setup/pair", "POST", {"panel": PANEL_ID, "code": "111111"}, auth=True)
        code, ans, _ = srv.req(q + "0")
        mac = hmac.new(b"424242", f"{PANEL_ID}\n{ans['key']}".encode(), hashlib.sha256).hexdigest() if code == 200 else ""
        check("pairing: a wrong code gives an answer the panel refuses", code == 200 and mac != ans["mac"])
        srv.req(q + "1", raw=True)                     # the panel counts the failure in its next request
        res = [p["result"] for p in srv.req("/api/setup", auth=True)[1]["panels"] if p["id"] == PANEL_ID]
        check("pairing: the Setup page says wrong code", res == ["wrong code"], str(res))
        srv.req(q + "1", raw=True)
        code, _, _ = srv.req("/api/setup/pair", "POST", {"panel": PANEL_ID, "code": "424242"}, auth=True)
        code, ans, _ = srv.req(q + "1")
        ok = code == 200 and hmac.compare_digest(
            hmac.new(b"424242", f"{PANEL_ID}\n{ans['key']}".encode(), hashlib.sha256).hexdigest(), ans["mac"])
        check("pairing: the right code gives the key, signed for this panel", ok)
        pem = ans["key"] if ok else ""
        check("pairing: the key's fingerprint is the advertised id", ok and fingerprint(pem) == server_id)
        check("pairing: the code is used once", srv.req(q + "1", raw=True)[0] == 204)

        # ---- stream and telemetry -------------------------------------------------------------------------------
        tele = f"/telemetry?id={PANEL_ID}&up=12&rssi=-50&heap=100000&fw=e2e&md5=" + "0" * 32
        code, _, _ = srv.req(tele, raw=True)
        check("telemetry: a report with nothing to send gets 204", code == 204)
        st = srv.req("/api/status")[1]["device"]
        check("telemetry: the panel shows as connected, with its id", st["connected"] and st["reported"].get("id") == PANEL_ID)
        conn = [p for p in srv.req("/api/setup", auth=True)[1]["panels"] if p["id"] == PANEL_ID]
        check("telemetry: Setup lists it as connected", conn and conn[0]["connected"])
        srv.req("/api/panel", "POST", {"app": "flight"}, auth=True)
        scenes = read_scene_events(srv.base, f"/stream?id={PANEL_ID}&up=13", 2,
                                   during=lambda: srv.req("/api/panel", "POST", {"app": "off"}, auth=True))
        check("stream: the panel gets the scene, then a new one when the app changes",
              len(scenes) == 2 and scenes[0]["nodes"] != scenes[1]["nodes"], f"{len(scenes)} scenes")
        check("setup: commands need the token", srv.req("/api/setup/command", "POST", {"panel": PANEL_ID, "cmd": "restart"})[0] == 401)
        srv.req("/api/setup/command", "POST", {"panel": PANEL_ID, "cmd": "restart"}, auth=True)
        code, d, _ = srv.req(tele)
        check("telemetry: a Setup command reaches the panel", code == 200 and d.get("cmd") == "restart", str(d))
        check("telemetry: ... once", srv.req(tele, raw=True)[0] == 204)
        srv.req("/api/setup/command", "POST", {"panel": PANEL_ID, "cmd": "forget_server"}, auth=True)
        code, d, _ = srv.req(tele)
        connected = srv.req("/api/status")[1]["device"]["connected"]
        listed = [p for p in srv.req("/api/setup", auth=True)[1]["panels"] if p["id"] == PANEL_ID and p["connected"]]
        check("forget: told to forget, the panel is no longer shown as connected",
              d.get("cmd") == "forget_server" and not connected and not listed, f"{d} connected={connected} {listed}")

        # ---- firmware updates -----------------------------------------------------------------------------------
        fw = tmp / "fake-firmware.bin"
        fw.write_bytes(os.urandom(200_000))
        r = subprocess.run(["zsh", str(tree / "server/scripts/publish_firmware.sh"), "--bin", str(fw)], env=env,
                           capture_output=True, text=True)
        check("ota: publish_firmware.sh --bin signs and publishes", r.returncode == 0, (r.stdout + r.stderr)[-300:])
        want = hashlib.md5(fw.read_bytes()).hexdigest()
        code, d, _ = srv.req(tele)
        check("ota: the new build is offered", code == 200 and d.get("md5") == want, str(d))
        code, body, hdr = srv.req("/firmware.bin", raw=True)
        check("ota: the download matches its MD5", code == 200 and hashlib.md5(body).hexdigest() == want == hdr.get("x-MD5"))
        code, sig, _ = srv.req("/firmware.sig", raw=True)
        (tmp / "pub.pem").write_text(pem)
        (tmp / "dl.bin").write_bytes(body)
        (tmp / "dl.sig").write_bytes(sig)
        v = subprocess.run(["openssl", "dgst", "-sha256", "-verify", str(tmp / "pub.pem"), "-signature", str(tmp / "dl.sig"),
                            str(tmp / "dl.bin")], capture_output=True, text=True)
        check("ota: the signature verifies with the key the panel learned when pairing", v.returncode == 0, v.stdout + v.stderr)
        check("ota: a panel already on that build is offered nothing",
              srv.req(tele.replace("0" * 32, want), raw=True)[0] == 204)
        (tree / "server/data/firmware/app.sig").unlink()
        code, d, _ = srv.req(tele.replace("md5=" + "0" * 32, "md5=" + "1" * 32))
        check("ota: nothing is offered without a signature", code == 204, str(d))
        check("ota: no build is offered to a panel that sends no id (old firmware)",
              srv.req(tele.replace(f"id={PANEL_ID}&", ""), raw=True)[0] == 204)

        # ---- a panel this Mac paired, later paired elsewhere and asking again (its other Mac went away) ----------
        srv.req(q + "0", raw=True)
        again = [p for p in srv.req("/api/setup", auth=True)[1]["panels"] if p["id"] == PANEL_ID]
        check("pairing: a panel paired here before, now asking again, is listed as waiting (not connected)",
              again and again[0]["waiting"] and again[0]["result"] != "paired", str(again))
        srv.req("/api/setup/pair", "POST", {"panel": PANEL_ID, "code": "777777"}, auth=True)
        code, ans, _ = srv.req(q + "0")
        check("pairing: ... and takes the code again", code == 200 and "key" in (ans or {}))

        # ---- a private checkout's own apps, on top of the public core ----------------------------------------------
        if a.with_private and (tree / "private").is_dir():
            cfg = json.loads((conf / "config.json").read_text())
            (conf / "config.json").write_text(json.dumps({**cfg, "extra": [str(tree / "private")]}))
            time.sleep(4)
            d = srv.req("/api/apps")[1]
            check("private: its apps load on top of the public core", not d["errors"], str(d["errors"])[:300])
            for app in [x for x in d["apps"] if x not in apps]:
                code, sc, _ = srv.req(f"/scene.json?app={urllib.request.quote(app)}", timeout=40)
                f = tmp / "scene.json"
                f.write_text(json.dumps(sc) if isinstance(sc, dict) else "")
                rr = subprocess.run([str(sim), str(f), str(tmp / "scene.png"), "30"], capture_output=True, text=True)
                check(f"private: {app} renders", code == 200 and isinstance(sc, dict) and "nodes" in sc and rr.returncode == 0,
                      f"{code} {str(sc)[:120]} {rr.stderr.strip()[:120]}")
            (conf / "config.json").write_text(json.dumps(cfg))

        # ---- the made-up warning screens, for developers ------------------------------------------------------------
        cfg = json.loads((conf / "config.json").read_text())
        (conf / "config.json").write_text(json.dumps({**cfg, "test_screens": True}))
        (tree / "server/apps/weather.py").touch()           # loaded again, so it reads the setting
        time.sleep(1)
        sims = [a for a in srv.req("/api/apps")[1]["apps"] if "/sim-" in a]
        drawn = [srv.req(f"/scene.json?app={a}", timeout=40) for a in sims]
        check("test screens: listed and drawn when asked for",
              len(sims) == 3 and all(code == 200 and sc.get("nodes") for code, sc, _ in drawn), str(sims))
        (conf / "config.json").write_text(json.dumps(cfg))
        (tree / "server/apps/weather.py").touch()

        show_file = tree / "server/show.json"
        default_show = show_file.read_text()
        show_file.write_text(json.dumps(json.loads(default_show) + ["demo"]))
        time.sleep(1)
        demos = [a for a in srv.req("/api/apps")[1]["apps"] if a.startswith("demo")]
        drawn = [srv.req(f"/scene.json?app={a}", timeout=40) for a in demos]
        check("demo screens: listed and drawn when added to show.json",
              len(demos) == 3 and all(code == 200 and sc.get("nodes") for code, sc, _ in drawn), str(demos))
        show_file.write_text(default_show)

        # ---- weather sources: the UK module's card, and a source of your own -------------------------------------
        def put_home(lat, lon, country, tz):
            srv.req("/api/setup", "POST", {"home": {"lat": lat, "lon": lon, "country": country}, "timezone": tz}, auth=True)
            return [c["title"] for c in srv.req("/api/app-settings?app=weather", auth=True)[1].get("sections", [])]

        where = json.loads((conf / "config.json").read_text())
        offered = set(srv.req("/api/apps")[1]["settings"])
        check("app settings: the flight apps offer theirs", {"planes", "flight"} <= offered, str(offered))
        uk = put_home(51.5074, -0.1278, "GB", "Europe/London")
        check("weather sources: a UK location offers the Met Office keys", "Met Office (UK)" in uk, str(uk))
        code, d, _ = srv.req("/api/setup/key", "POST", {"name": "metoffice_nswws_key", "value": ""}, auth=True)
        check("weather sources: its keys can be saved and removed", code == 200, str(d))
        us = put_home(38.0293, -78.4767, "US", "America/New_York")
        check("weather sources: a US location doesn't", us == [], str(us))
        code, _, _ = srv.req("/api/app-settings", "POST", {"app": "planes", "index": 0, "values": {"from": "SW", "to": "NW", "max_up": "70"}}, auth=True)
        fields = {f["name"]: f["value"] for f in srv.req("/api/app-settings?app=planes", auth=True)[1]["sections"][0]["fields"]}
        check("app settings: the window you see is saved", code == 200 and fields["from"] == "SW" and fields["max_up"] == 70, str(fields))
        check("app settings: nonsense is refused",
              srv.req("/api/app-settings", "POST", {"app": "planes", "index": 0, "values": {"from": "nowhere"}}, auth=True)[0] == 400)
        check("app settings: changing needs the token",
              srv.req("/api/app-settings", "POST", {"app": "planes", "index": 0, "values": {}})[0] == 401)
        r = subprocess.run([str(tree / ".venv/bin/python3") if (tree / ".venv").is_dir() else "/usr/bin/python3",
                            str(tree / "tests/radar_screens.py")], env=env, capture_output=True, text=True, timeout=60)
        check("flight radar: the card, the window and the map draw", r.returncode == 0, (r.stdout + r.stderr)[-400:])
        r = subprocess.run([str(tree / ".venv/bin/python3") if (tree / ".venv").is_dir() else "/usr/bin/python3",
                            str(tree / "tests/flight_screens.py")], env=env, capture_output=True, text=True, timeout=60)
        check("flight tracker: the details, the globes and the overhead card draw", r.returncode == 0, (r.stdout + r.stderr)[-400:])
        mine_src = tmp / "my-source" / "lib"
        mine_src.mkdir(parents=True)
        (mine_src / "weather_test.py").write_text(
            "def warnings():\n    return [{'level': 'RED', 'label': 'Test Warning', 'from': None, 'to': None, 'active': True}]\n")
        cfg = json.loads((conf / "config.json").read_text())
        (conf / "config.json").write_text(json.dumps({**cfg, "extra": [str(mine_src.parent)]}))
        seen = False
        for _ in range(90):
            time.sleep(1)
            sc = srv.req("/scene.json?app=weather", timeout=40)[1]
            if any("TEST WARNING" in (n.get("text") or "") for n in sc.get("nodes", [])):
                seen = True
                break
        check("weather sources: a source of your own shows its warning on the radar", seen,
              str([n.get("text") for n in sc.get("nodes", []) if n.get("text")]) + str(srv.req("/api/apps")[1].get("errors"))[-300:])
        (conf / "config.json").write_text(json.dumps(where))

        # ---- your own folder ------------------------------------------------------------------------------------
        mine = tmp / "my-panel"
        shutil.copytree(tree / "examples", mine)
        cfg = json.loads((conf / "config.json").read_text())
        (conf / "config.json").write_text(json.dumps({**cfg, "extra": [str(mine)]}))
        seen = False
        for _ in range(20):
            time.sleep(0.5)
            d = srv.req("/api/apps")[1]
            if "hello" in d["apps"]:
                seen = True
                break
        check("plugins: an app in your own folder appears without a restart", seen)
        check("plugins: ... with its tab", "hello" in [t["id"] for t in srv.req("/api/tabs")[1]["tabs"]])
        before = srv.req("/scene.json?app=hello")[1]
        app_file = mine / "apps" / "hello.py"
        app_file.write_text(app_file.read_text().replace("Hello from your app!", "Edited by the test"))
        changed = False
        for _ in range(20):
            time.sleep(0.5)
            after = srv.req("/scene.json?app=hello")[1]
            if any(n.get("text") == "Edited by the test" for n in after.get("nodes", [])):
                changed = True
                break
        check("plugins: an edit is live within seconds", changed and before != after)
        (mine / "apps" / "broken.py").write_text("def broken():\n    raise RuntimeError('on purpose')\nAPPS = {'broken': broken}\n")
        time.sleep(3)
        code, _, _ = srv.req("/scene.json?app=broken")
        check("plugins: an app that raises doesn't take the server down", srv.req("/api/apps")[0] == 200)
        (mine / "apps" / "broken.py").unlink()

        # ---- the show list: your folder's show.json replaces server/show.json ------------------------------------
        public_apps = {x.split("/")[0] for x in apps}
        check("show list: the default offers the public apps", public_apps == {"weather", "planes", "flight", "off"},
              str(sorted(public_apps)))
        show = mine / "show.json"
        saved = show.read_text()
        show.write_text(json.dumps(["hello", "weather"]))
        time.sleep(1)
        shown_apps = {x.split("/")[0] for x in srv.req("/api/apps")[1]["apps"]}
        shown_tabs = {t["id"] for t in srv.req("/api/tabs")[1]["tabs"]}
        check("show list: your folder's list picks the apps", shown_apps == {"hello", "weather"}, str(sorted(shown_apps)))
        check("show list: ... and the tabs", shown_tabs == {"hello", "weather"}, str(sorted(shown_tabs)))
        show.write_text(saved)

        # ---- the panel's own screens --------------------------------------------------------------------------------
        for screen, want_qr in (("wifi", "WIFI:S:Pixelbricks-3F9A;;"), ("phone", None), ("find", None), ("lost", None), ("pair", None)):
            out = tmp / f"sys-{screen}.png"
            rr = subprocess.run([str(sim), f"system:{screen}", str(out), "0"], capture_output=True, text=True)
            ok = rr.returncode == 0
            if ok and screen in ("wifi", "find") and shutil.which("swift"):
                qr = subprocess.run(["swift", str(HERE / "qr_read.swift"), str(out)], capture_output=True, text=True, timeout=180)
                text = qr.stdout.strip()
                ok = text == want_qr if want_qr else text == "https://github.com/astreet/pixelbricks/tree/main/new"
                check(f"screens: {screen} QR code reads", ok, text)
            else:
                check(f"screens: {screen} renders", ok, rr.stderr)

        # ---- the event log after a panel restart ------------------------------------------------------------------
        panel = "id=aabbcc"
        srv.req(f"/telemetry?{panel}&up=500&rst=1")
        # a restart: the panel opens its stream first, with its uptime only
        with socket.create_connection(("127.0.0.1", port), timeout=10) as sock:
            sock.sendall(f"GET /stream?{panel}&up=2 HTTP/1.1\r\nHost: x\r\n\r\n".encode())
            sock.recv(64)
        srv.req(f"/telemetry?{panel}&up=6&rst=3&rssi=-40")
        events = [e["text"] for e in srv.req("/api/status")[1]["device"]["events"]]
        restarts = [t for t in events if t.startswith("Panel restarted")]
        check("status: a restart is logged once, with its reason", restarts == ["Panel restarted (software restart)"],
              str(restarts))

        # ---- secrets stay out of the log --------------------------------------------------------------------------
        if server_proc:
            api_token = (conf / "api_token").read_text().strip()
            srv.req("/api/setup/qr?text=" + urllib.request.quote(f"http://mac.local/#token={api_token}", safe=""), auth=True)
            srv.req(f"/nothing?token={api_token}")
            time.sleep(0.5)
            log = (tmp / "server.log").read_text(errors="replace")
            check("log: the API token is never written to it", api_token not in log and "(hidden)" in log)
            routine = re.findall(r'GET /(?:telemetry|scene\.json)[^"]*" 20[04] ', log)
            check("log: routine polls don't fill it (failures are still logged)", not routine and "broken" in log, str(routine[:3]))

        # ---- the setup network's page (firmware/lib/portal, built for the Mac) -----------------------------------
        page = tmp / "portal_page"
        rr = subprocess.run(["c++", "-std=c++17", "-I", str(tree / "firmware/lib/portal"), str(tree / "tests/portal_page.cpp"),
                             str(tree / "firmware/lib/portal/Portal.cpp"), "-o", str(page)], capture_output=True, text=True)
        check("setup page: builds on the Mac", rr.returncode == 0, rr.stderr[-300:])
        if rr.returncode == 0:
            out = lambda *a: subprocess.run([str(page), *a], capture_output=True, text=True).stdout
            form = out("form")
            names = re.findall(r'<option value="([^"]*)"', form)
            check("setup page: a menu of the networks, strongest first, each once, then Other",
                  names == ["Home Wi-Fi", "Cafe &lt;Free&gt; &amp; &quot;Fast&quot;", "Neighbour 5G", ""], str(names))
            check("setup page: open networks marked", "(open)</option>" in form)
            check("setup page: no typed name box unless Other is chosen", "<option value=\"\" selected" not in form)
            other = out("form", "Hidden One")
            check("setup page: a name not in the list comes back under Other",
                  '<option value="" selected' in other and 'value="Hidden One"' in other)
            again = out("form", "Neighbour 5G")
            check("setup page: the name tried last is selected again", '<option value="Neighbour 5G" selected>' in again)
            check("setup page: nothing found still offers Other", '<option value="" selected' in out("empty"))
            check("setup page: waits for the scan", "Looking for Wi-Fi" in out("scanning") and "refresh" in out("scanning"))

        # ---- the renderer's own checks ------------------------------------------------------------------------------
        r = subprocess.run(["sh", str(tree / "sim/test_golden.sh")], capture_output=True, text=True, timeout=600)
        check("renderer: sim/test_golden.sh", r.returncode == 0, r.stdout[-400:])

        if a.firmware:
            pio = shutil.which("pio") or str(Path.home() / ".local/bin/pio")
            r = subprocess.run([pio, "run", "-d", str(tree / "firmware"), "-e", "app"], capture_output=True, text=True, timeout=1800)
            check("firmware: builds", r.returncode == 0, (r.stdout[-600:] + "\n" + r.stderr[-1500:]).strip())
            elf = tree / "firmware/.pio/build/app/firmware.elf"
            if elf.exists():
                syms = subprocess.run(["strings", str(elf)], capture_output=True, text=True).stdout
                # every P-256 public key in PEM starts with this (its algorithm identifiers); the crypto library itself
                # carries the "BEGIN PUBLIC KEY" header text, so look for a key, not the header
                check("firmware: no signing key built in (it is learned when pairing)",
                      "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAE" not in syms)
                if not (tree / "private").is_dir():
                    check("firmware: public fonts only (no FreeSans, which is GPL)", "FreeSans" not in syms)
    finally:
        if server_proc:
            server_proc.terminate()
        else:
            subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{label}"], capture_output=True)
            (home / "Library/LaunchAgents" / f"{label}.plist").unlink(missing_ok=True)
        if a.keep:
            print(f"kept {tmp}")
        else:
            shutil.rmtree(tmp, ignore_errors=True)
    failed = [n for n, ok, _ in results if not ok]
    print(f"\n{len(results) - len(failed)} passed, {len(failed)} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
