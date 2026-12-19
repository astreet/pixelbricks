"""Firmware updates over Wi-Fi.

`scripts/publish_firmware.sh` builds the app firmware and copies it to data/firmware/app.bin. The panel sends the MD5 of
the firmware it is running with its health report every few seconds; when a published build differs, the report's reply
says so, and the panel downloads /firmware.sig and /firmware.bin and restarts into it, but only if the signature (made
with the key that only this Mac has, ~/.config/pixelbricks/ota_key.pem) checks out against the public key compiled into the
firmware. The server does not check anything: whatever it serves, the panel decides. The MD5 only tells builds apart.
Nothing is offered until something is published, and USB flashing stays the way back.
"""
import hashlib
from pathlib import Path

FILE = Path(__file__).parent / "data" / "firmware" / "app.bin"
SIG = FILE.with_suffix(".sig")      # DER ECDSA P-256 signature of the SHA-256 of app.bin
_cache = {"mtime": None, "md5": None, "size": 0}


def offered():
    """{"md5", "size"} of the published firmware, or None."""
    try:
        m = FILE.stat().st_mtime
        SIG.stat()
    except OSError:
        return None
    if m != _cache["mtime"]:
        data = FILE.read_bytes()
        _cache.update(mtime=m, md5=hashlib.md5(data).hexdigest(), size=len(data))
    return {"md5": _cache["md5"], "size": _cache["size"]}


def update_for(running_md5):
    """The published build's MD5 if the panel (running running_md5) should switch to it, else None."""
    o = offered()
    if not o or not running_md5 or running_md5 == o["md5"]:
        return None
    return o["md5"]


def binary():
    return FILE.read_bytes(), offered()["md5"]


def signature():
    return SIG.read_bytes()
