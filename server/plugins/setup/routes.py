"""The setup tab's endpoints: pair a panel, set where it is and what it shows, and connect a phone.

Searches go to free services that need no key: OpenStreetMap's Nominatim (addresses, postcodes and places; only when
Search is pressed, as its rules ask) and Open-Meteo (each result's time zone, and places if Nominatim has nothing). The
optional FlightAware key is stored as a file next to config.json; its value is never sent back.
"""
import json
import re
import subprocess
import threading
import urllib.parse
import urllib.request
from pathlib import Path

import config
import pixelbricks
import mapdata
import pairing
import simbin
import weather
from pixelbricks import HttpError, Route

UA = {"User-Agent": pixelbricks.USER_AGENT}
KEYS = {   # file name -> (card it is listed on, what it is for); all optional
    "aeroapi_key": ("flightaware", "AeroAPI key (flight tracking)"),
}


def _get(url, headers=None):
    return pixelbricks.get_json(url, {**UA, **(headers or {})})


# ---- panels --------------------------------------------------------------------------------------------------------
def pair_poll(req):
    """An unpaired panel asking (it shows its code meanwhile). No token: the code is what proves who is pairing."""
    try:
        fails = int(req.query.get("fails", 0))
    except ValueError:
        fails = 0
    ans = pairing.poll(req.query.get("panel", ""), req.ip, req.query.get("name"), fails)
    return ans if ans else pixelbricks.Response(b"", "text/plain", 204)


def pair(req):
    b = req.json()
    try:
        pairing.pair(b.get("panel", ""), b.get("code", ""))
    except (ValueError, LookupError) as e:
        raise HttpError(400, str(e))
    pixelbricks.log_event(f"Pairing code entered for panel {b.get('panel')}")
    return {"ok": True}


def command(req):
    """Restart a connected panel, or make it forget this Mac (and its Wi-Fi): what holding BOOT does, from here."""
    b = req.json()
    try:
        pairing.command(b.get("panel", ""), b.get("cmd", ""))
    except (ValueError, LookupError) as e:
        raise HttpError(400, str(e))
    return {"ok": True}


# ---- settings ------------------------------------------------------------------------------------------------------
def _phone_url(req):
    try:
        host = subprocess.run(["/usr/sbin/scutil", "--get", "LocalHostName"], capture_output=True, text=True).stdout.strip()
    except OSError:
        return None
    port = req._h.server.server_address[1]
    token = req.headers.get("Authorization", "")[7:].strip()
    return f"http://{host}.local:{port}/#token={token}" if host else None


def state(req):
    c = config.load()
    return {
        "server_id": pairing.server_id(),
        "panels": pairing.panels(),
        "home": c.get("home"),
        "timezone": c.get("timezone"),
        "units": config.units(),
        "schedule": c.get("schedule"),
        "keys": [{"name": k, "group": g, "label": v, "set": (config.DIR / k).exists()} for k, (g, v) in KEYS.items()],
        "cards": [{"title": c["title"], "note": c["note"],
                   "keys": [{"name": k, "label": v, "set": (config.DIR / k).exists()} for k, v in c["keys"].items()]}
                  for c in weather.setup_cards()],
        "phone_url": _phone_url(req),
    }


def _timezone(lat, lon):
    d = _get(f"https://api.open-meteo.com/v1/forecast?latitude={lat:.4f}&longitude={lon:.4f}&timezone=auto&forecast_days=1")
    return (d or {}).get("timezone")


def _addresses(q):
    """Nominatim's answers for an address, postcode or place name, as places."""
    found = _get("https://nominatim.openstreetmap.org/search?format=jsonv2&addressdetails=1&limit=5&accept-language=en&q="
                 + urllib.parse.quote(q))
    out = []
    for r in found or []:
        a = r.get("address") or {}
        street = " ".join(x for x in (a.get("house_number"), a.get("road")) if x)
        town = next((a[k] for k in ("city", "town", "village", "hamlet", "municipality", "county") if a.get(k)), None)
        # the street, else what was found itself (a neighbourhood or postcode keeps its name), then where it is
        label = ", ".join(dict.fromkeys(x for x in (street or r.get("name"), town, a.get("state"), a.get("country")) if x))
        lat, lon = float(r["lat"]), float(r["lon"])
        if any(p["name"] == label for p in out):        # the same address twice, metres apart
            continue
        out.append({"name": label, "lat": lat, "lon": lon, "timezone": _timezone(lat, lon),
                    "country": (a.get("country_code") or "").upper() or None})
    return out


def _towns(q):
    d = _get("https://geocoding-api.open-meteo.com/v1/search?count=8&language=en&format=json&name=" + urllib.parse.quote(q))
    out = []
    for r in (d or {}).get("results") or []:
        label = ", ".join(x for x in (r.get("name"), r.get("admin1"), r.get("country")) if x)
        out.append({"name": label, "lat": r["latitude"], "lon": r["longitude"], "timezone": r.get("timezone"),
                    "country": r.get("country_code")})
    return out


def places(req):
    """Places matching q: a street address, a postcode, or a town or city, anywhere."""
    q = (req.query.get("q") or "").strip()
    if len(q) < 2:
        return {"places": []}
    try:
        out = _addresses(q)
    except (HttpError, OSError, ValueError, KeyError):
        out = []
    return {"places": out or _towns(q)}


def _time(v):
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v or ""):
        raise HttpError(400, f"bad time {v!r} (HH:MM)")
    return v


def save(req):
    """Save the settings sent (only the keys present). null removes a setting."""
    b = req.json()
    out = {}
    if "home" in b:
        h = b["home"]
        try:
            lat, lon = float(h["lat"]), float(h["lon"])
        except (KeyError, TypeError, ValueError):
            raise HttpError(400, "home needs lat and lon")
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise HttpError(400, "home is off the map")
        out["home"] = {"lat": round(lat, 5), "lon": round(lon, 5), "name": str(h.get("name") or "")[:80]}
        if h.get("country"):        # a new place sets the units its country uses (changeable below)
            out["home"]["country"] = str(h["country"])[:2].upper()     # which weather sources apply
            out["units"] = config.units_for(str(h["country"])[:2])
    if "timezone" in b:
        from zoneinfo import ZoneInfo
        try:
            ZoneInfo(b["timezone"])
        except Exception:
            raise HttpError(400, "unknown time zone")
        out["timezone"] = b["timezone"]
    if "units" in b:
        u, ok = b["units"] or {}, {"temp": ("C", "F"), "clock": ("24h", "12h"), "distance": ("km", "mi")}
        if not all(u.get(k) in v for k, v in ok.items()):
            raise HttpError(400, "units: temp C or F, clock 24h or 12h, distance km or mi")
        out["units"] = {k: u[k] for k in ok}
    if "schedule" in b:
        s = b["schedule"]
        out["schedule"] = None if s is None else {"off": _time(s.get("off")), "on": _time(s.get("on"))}
    config.update(**out)
    pixelbricks.log_event("Settings changed: " + ", ".join(sorted(out)))
    if "home" in out:
        threading.Thread(target=_build_map, daemon=True).start()
    return {"ok": True}


def _build_map():
    """The weather map's land, coast and rivers for the new home (a download the first time: about a minute)."""
    try:
        mapdata.build(pixelbricks.log_event)
        pixelbricks.invalidate("weather")
    except Exception as e:
        pixelbricks.log_event(f"Weather map not built: {e}")


def set_key(req):
    """Store (or with an empty value, remove) one of the optional keys."""
    b = req.json()
    name, value = b.get("name"), (b.get("value") or "").strip()
    labels = {**{k: v for k, (_, v) in KEYS.items()}, **weather.source_keys()}
    if name not in labels:
        raise HttpError(400, "unknown key")
    f = config.DIR / name
    if not value:
        f.unlink(missing_ok=True)
    else:
        if len(value) > 4000 or not re.fullmatch(r"[\x21-\x7e]+", value):
            raise HttpError(400, "that doesn't look like a key")
        tmp = f.with_suffix(".tmp")
        tmp.touch(mode=0o600)
        tmp.write_text(value + "\n")
        tmp.replace(f)
    pixelbricks.log_event(f"Key {'removed' if not value else 'saved'}: {labels[name]}")
    return {"ok": True}


def qr(req):
    """A QR code for text, as rows of 0/1 (drawn by the page). Made by the same encoder the panel uses."""
    text = req.query.get("text") or ""
    if not text or len(text) > 250:
        raise HttpError(400, "text needed (up to 250 characters)")
    r = subprocess.run([str(simbin.ensure_sim()), "qr", text], capture_output=True, text=True)
    if r.returncode:
        raise HttpError(400, r.stderr.strip() or "cannot make a QR code")
    return {"rows": r.stdout.split()}


ROUTES = [
    Route("GET", r"^/pair$", pair_poll, auth=False, quiet=True),
    Route("GET", r"^/api/setup$", state, auth=True),
    Route("POST", r"^/api/setup/pair$", pair),
    Route("POST", r"^/api/setup/command$", command),
    Route("GET", r"^/api/setup/places$", places, auth=True),
    Route("POST", r"^/api/setup$", save),
    Route("POST", r"^/api/setup/key$", set_key),
    Route("GET", r"^/api/setup/qr$", qr, auth=True),
]
