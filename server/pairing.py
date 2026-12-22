"""How a panel finds this server and comes to trust it.

Finding: the server advertises itself on the local network over mDNS as `_pixelbricks._tcp` (macOS's own `dns-sd`), with
its id in the TXT record. A panel looks for that service whenever it has no server or its server stops answering.

Trusting: firmware updates are signed with this Mac's key (~/.config/pixelbricks/ota_key.pem, made here if missing). A
panel learns the public half once, when it is paired, and from then on installs only firmware signed with it; the id is
a fingerprint of that public key, so a paired panel looks only for its own server. Pairing:
  1. an unpaired panel shows a 6-digit code and asks each server it finds, every 2 s: GET /pair?panel=<id>&fails=<n>;
  2. someone types the code on this server's setup page (POST /api/setup/pair);
  3. the panel's next request gets the public key with HMAC-SHA256(code, panel id + "\n" + key). The panel checks it
     with its own code and keeps the key only if it matches, so a server without the code cannot pair it. After five
     wrong codes the panel picks a new one.
A paired panel forgets its server only by a long press on its BOOT button (or a USB flash).
"""
import base64
import hashlib
import hmac
import os
import re
import socket
import subprocess
import sys
import threading
import time

import config

KEY = config.DIR / "ota_key.pem"
SERVICE = "_pixelbricks._tcp"
# Panels flashed before the rename look for this one. Advertised as well until every panel has had an update (a panel
# only gets updates once paired, and to pair it must first find the server).
OLD_SERVICE = "_ledwall._tcp"
WAITING_S = 10          # a panel that has not asked for this long is no longer listed as waiting
_lock = threading.Lock()
_panels = {}            # panel id -> {"ip", "name", "seen", "polled", "fails", "code", "sent_fails", "result", "cmd"}
CONNECTED_S = 30        # a paired panel that has reported within this long is listed as connected
COMMANDS = ("restart", "forget_server", "forget_wifi")
_pem = {"mtime": None, "pem": None, "id": None}


def ensure_key():
    """Make the signing key if there is none (owner-only)."""
    if KEY.exists():
        return
    KEY.parent.mkdir(parents=True, exist_ok=True)
    old = os.umask(0o077)
    try:
        subprocess.run(["openssl", "ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", str(KEY)], check=True,
                       capture_output=True)
    finally:
        os.umask(old)


def public_pem():
    """The signing key's public half, PEM text (what the panel stores)."""
    m = KEY.stat().st_mtime
    if m != _pem["mtime"]:
        pem = subprocess.run(["openssl", "ec", "-in", str(KEY), "-pubout"], check=True, capture_output=True,
                             text=True).stdout
        der = base64.b64decode("".join(l for l in pem.splitlines() if l and not l.startswith("-----")))
        _pem.update(mtime=m, pem=pem, id=hashlib.sha256(der).hexdigest()[:16])
    return _pem["pem"]


def server_id():
    """First 8 bytes of the SHA-256 of the public key (DER), hex. The panel computes the same from the key it stores."""
    public_pem()
    return _pem["id"]


def poll(panel, ip, name, fails):
    """An unpaired panel asking. Returns the pairing answer once a code has been entered for it, else None."""
    if not re.fullmatch(r"[0-9a-f]{6,12}", panel or ""):
        return None
    with _lock:
        p = _panels.setdefault(panel, {"code": None, "result": None, "sent_fails": None})
        now = time.time()
        quiet = now - p.get("polled", now)
        if quiet > WAITING_S:                   # seen once: a code typed meanwhile is refused ("not waiting to pair")
            print(f"pairing: panel {panel} asked again after {quiet:.0f} s of silence", file=sys.stderr)
        p.update(ip=ip, name=(name or "")[:32], seen=now, polled=now, fails=fails)
        if p["result"] == "paired":             # it was paired with us, then with another Mac: asking again means it isn't now
            p.update(result=None, cmd=None)
        if p["result"] == "sent" and p["sent_fails"] is not None and fails > p["sent_fails"]:
            p["result"] = "wrong code"          # the panel tried the key we sent and its HMAC did not match
        code, p["code"] = p["code"], None
        if not code:
            return None
        p.update(result="sent", sent_fails=fails)
    pem = public_pem()
    mac = hmac.new(code.encode(), f"{panel}\n{pem}".encode(), hashlib.sha256).hexdigest()
    return {"key": pem, "mac": mac}


def pair(panel, code):
    """Code typed on the setup page for a waiting panel: sent with its next request."""
    code = re.sub(r"\D", "", code or "")
    if len(code) != 6:
        raise ValueError("the code is 6 digits")
    with _lock:
        p = _panels.get(panel)
        if not p or time.time() - p.get("polled", 0) > WAITING_S:
            raise LookupError("that panel is not waiting to pair")
        p.update(code=code, result="pending")


def paired(panel, ip=None):
    """A paired panel's health report (only panels paired with this Mac send one with their id)."""
    if not re.fullmatch(r"[0-9a-f]{6,12}", panel or ""):
        return
    with _lock:
        p = _panels.setdefault(panel, {"code": None, "sent_fails": None, "name": f"Pixelbricks-{panel[-4:].upper()}"})
        p.update(result="paired", seen=time.time(), ip=ip or p.get("ip"))
        p.pop("polled", None)                   # if it asks to pair again, that isn't a gap in the asking


def command(panel, cmd):
    """Queue a command for a connected panel: it gets it with the answer to its next report (within ~5 s)."""
    if cmd not in COMMANDS:
        raise ValueError("unknown command")
    with _lock:
        p = _panels.get(panel)
        if not p or p.get("result") != "paired" or time.time() - p["seen"] > CONNECTED_S:
            raise LookupError("that panel is not connected")
        p["cmd"] = cmd


def take_command(panel):
    """The command waiting for this panel, if any (handed over once)."""
    with _lock:
        p = _panels.get(panel)
        if not p:
            return None
        cmd, p["cmd"] = p.get("cmd"), None
        if cmd and cmd.startswith("forget"):    # it restarts unpaired: not connected any more, whatever it just reported
            p["result"] = None
        return cmd


def panels():
    """Panels asking to pair, connected ones, and recent results: [{"id", "name", "ip", "waiting", "connected", "result"}]."""
    now = time.time()
    with _lock:
        out = []
        for k, p in list(_panels.items()):
            if now - p["seen"] > 600:
                del _panels[k]
                continue
            out.append({"id": k, "name": p["name"], "ip": p["ip"], "waiting": now - p.get("polled", 0) <= WAITING_S,
                        "connected": p.get("result") == "paired" and now - p["seen"] <= CONNECTED_S,
                        "result": p["result"]})
        return out


# `dns-sd -R` registers the service for as long as it runs. It must not outlive the server (a stale record would point
# panels at nothing), and a killed server cannot clean up after itself, so a small shell watches the server's process and
# stops dns-sd when it is gone.
_WATCH = 'dns-sd -R "$1" "$2" local "$3" "id=$4" >/dev/null 2>&1 & d=$!; trap "kill $d 2>/dev/null" EXIT; ' \
         'while kill -0 "$5" 2>/dev/null && kill -0 $d 2>/dev/null; do sleep 2; done'


def advertise(port, log=print, services=(SERVICE, OLD_SERVICE)):
    """Advertise this server over mDNS until it exits (restarting dns-sd if it stops)."""
    for service in services:
        _advertise_one(port, log, service)


def _advertise_one(port, log, service):
    def run():
        name = f"Pixelbricks on {socket.gethostname().split('.')[0]}"
        while True:
            try:
                subprocess.run(["/bin/sh", "-c", _WATCH, "sh", name, service, str(port), server_id(), str(os.getpid())],
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError as e:
                log(f"mDNS: cannot advertise ({e}); panels need the server's address")
                return
            time.sleep(5)
    threading.Thread(target=run, daemon=True).start()
