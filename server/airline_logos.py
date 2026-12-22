"""Airline logos for the flight radar's card.

A callsign's first three letters are the airline's ICAO code (BAW, ASA, ...). The first time an airline is seen, its logo
is fetched in the background from a public collection (Jxck-S/airline-logos), converted for the panel and cached in
assets/lwi/logo/<ICAO>.lwi. Until then lookup() returns None and the card simply has no logo.

The logos are airline trademarks, gathered by that collection under a fair-use notice, not licensed: none are kept in this
repository, and they are for a private display.
"""
import colorsys
import hashlib
import io
import re
import struct
import sys
import threading
import time
import urllib.request

import config

DIR = config.ROOT / "assets" / "lwi" / "logo"
SOURCES = ["https://raw.githubusercontent.com/Jxck-S/airline-logos/main/flightaware_logos/{c}.png",
           "https://raw.githubusercontent.com/Jxck-S/airline-logos/main/radarbox_logos/{c}.png"]
SIZE = 31
RETRY_S = 6 * 3600

_lock = threading.Lock()
_busy, _missed = set(), {}


def convert(png):
    """A logo PNG (bytes) as the panel's image: cropped to its content so thin logos fill the square, and dark colours
    lifted, because LEDs make navy and dark red nearly vanish."""
    from PIL import Image
    im = Image.open(io.BytesIO(png)).convert("RGBA")
    bg = Image.new("RGBA", im.size, (0, 0, 0, 255))
    bg.alpha_composite(im)
    im = bg.convert("RGB")
    box = im.convert("L").point(lambda v: 255 if v > 10 else 0).getbbox()
    if box:
        im = im.crop(box)
    s = min(SIZE / im.width, SIZE / im.height)
    small = im.resize((max(1, round(im.width * s)), max(1, round(im.height * s))), Image.LANCZOS)
    canvas = Image.new("RGB", (SIZE, SIZE))
    canvas.paste(small, ((SIZE - small.width) // 2, (SIZE - small.height) // 2))
    data = bytearray()
    for y in range(SIZE):
        for x in range(SIZE):
            h, sat, v = colorsys.rgb_to_hsv(*(c / 255 for c in canvas.getpixel((x, y))))
            if v > 0.02:
                v, sat = min(1.0, v ** 0.55 * 1.05), min(1.0, sat * 1.25)
            r, g, b = (int(c * 255) for c in colorsys.hsv_to_rgb(h, sat, v))
            c565 = ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)
            data += struct.pack("<H", c565 or (1 if v > 0.02 else 0))
    return b"LWI1" + struct.pack("<HH", SIZE, SIZE) + bytes(data)


def _fetch(code):
    try:
        for url in SOURCES:
            try:
                req = urllib.request.Request(url.format(c=code), headers={"User-Agent": "pixelbricks/0.1"})
                with urllib.request.urlopen(req, timeout=15) as r:
                    blob = convert(r.read(2_000_000))
                break
            except Exception as e:
                last = e
        else:
            raise last
        DIR.mkdir(parents=True, exist_ok=True)
        tmp = DIR / f"{code}.tmp"
        tmp.write_bytes(blob)
        tmp.replace(DIR / f"{code}.lwi")
    except Exception as e:
        print(f"logo {code}: {e}", file=sys.stderr)
        with _lock:
            _missed[code] = time.time()
    finally:
        with _lock:
            _busy.discard(code)


def lookup(callsign):
    """(asset id, content hash) of the airline's logo if it is ready, else None (and starts fetching it)."""
    m = re.match(r"^([A-Z]{3})\d", (callsign or "").upper())
    if not m:
        return None
    code = m.group(1)
    path = DIR / f"{code}.lwi"
    if path.exists():
        return f"logo/{code}", hashlib.sha1(path.read_bytes()).hexdigest()[:8]
    with _lock:
        if code in _busy or time.time() - _missed.get(code, 0) < RETRY_S or len(_busy) >= 2:
            return None
        _busy.add(code)
    threading.Thread(target=_fetch, args=(code,), daemon=True).start()
    return None
