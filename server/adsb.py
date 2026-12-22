"""Aircraft from the free ADS-B feeds (adsb.fi, then adsb.lol), routes from adsbdb, airports from the standing-data
tables: what the planes and flight apps need, with no antenna of your own.

The feeds are run by volunteers and rate limited. So: at most one request every FETCH_MIN_S however many screens ask,
only while something is being shown (the caller asks), and a source that answers 429 is left alone for longer each
time (BACKOFF_429_S), remembered across restarts. Be kind to them if you change this.

Nothing is guessed: a route that cannot be this plane's (the databases sometimes hold another flight with the same
callsign) is dropped rather than shown, and an aircraft without a position is left out.
"""
import csv
import io
import json
import math
import threading
import time
import urllib.error
import urllib.request

import config

UA = {"User-Agent": "pixelbricks/0.1 (github.com/astreet/pixelbricks)"}
SOURCES = [   # tried in order; both answer in the readsb (ADS-B Exchange v2) record format
    {"name": "adsb.fi", "point": "https://opendata.adsb.fi/api/v3/lat/{lat}/lon/{lon}/dist/{nm}",
     "callsign": "https://opendata.adsb.fi/api/v2/callsign/{cs}"},
    {"name": "adsb.lol", "point": "https://api.adsb.lol/v2/point/{lat}/{lon}/{nm}",
     "callsign": "https://api.adsb.lol/v2/callsign/{cs}"},
]
FETCH_MIN_S = 5.0
BACKOFF_429_S = (60, 120, 300, 600)
BACKOFF_ERR_S = 15.0
BACKOFF_FILE = config.state_file("adsb_backoff.json")
STANDING = "https://raw.githubusercontent.com/vradarserver/standing-data/main"   # community route and airport tables

_lock = threading.Lock()
_src = {}            # name -> {"retry_at", "strikes", "error"}
_cache = {}          # request key -> (fetched_at, value)
_lookups = {}        # (kind, key) -> (expires, value)
_inflight = set()


class Unavailable(Exception):
    """No source could answer just now (rate limited, down, or no network)."""


def _load_backoff():
    try:
        saved = json.loads(BACKOFF_FILE.read_text())
    except (OSError, ValueError):
        saved = {}
    for s in SOURCES:
        b = saved.get(s["name"], {})
        _src[s["name"]] = {"retry_at": float(b.get("retry_at", 0)), "strikes": int(b.get("strikes", 0)), "error": None}


_load_backoff()


def _save_backoff():
    try:
        BACKOFF_FILE.parent.mkdir(parents=True, exist_ok=True)
        BACKOFF_FILE.write_text(json.dumps({n: {"retry_at": s["retry_at"], "strikes": s["strikes"]} for n, s in _src.items()}))
    except OSError:
        pass


def _get(url, timeout=8):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return json.load(r)


def _ask(kind, key, **fmt):
    """One answer for request `kind` ("point" or "callsign") from the first source that will give it, cached for
    FETCH_MIN_S under `key`. Raises Unavailable."""
    now = time.time()
    with _lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < FETCH_MIN_S:
            return hit[1]
        _cache[key] = (now, hit[1] if hit else None)          # claim it: concurrent callers get the last answer
        ready = [s for s in SOURCES if now >= _src[s["name"]]["retry_at"]]
    for s in ready:
        st = _src[s["name"]]
        try:
            d = _get(s[kind].format(**fmt))
            ac = d.get("ac") if d.get("ac") is not None else d.get("aircraft")
            if ac is None:
                raise ValueError("unexpected answer")
            with _lock:
                st.update(error=None, strikes=0, retry_at=0.0)
                _cache[key] = (time.time(), ac)
                _save_backoff()
            return ac
        except urllib.error.HTTPError as e:
            with _lock:
                if e.code == 429:
                    st["strikes"] += 1
                    st.update(error="rate limited", retry_at=time.time() + BACKOFF_429_S[min(st["strikes"], len(BACKOFF_429_S)) - 1])
                else:
                    st.update(error=f"HTTP {e.code}", retry_at=time.time() + BACKOFF_ERR_S)
                _save_backoff()
        except Exception as e:
            with _lock:
                st.update(error=type(e).__name__, retry_at=time.time() + BACKOFF_ERR_S)
    if hit and hit[1] is not None:
        return hit[1]                                         # a few seconds stale beats nothing
    raise Unavailable("; ".join(f"{n}: {s['error']}" for n, s in _src.items() if s["error"]) or "no source ready")


def bearing_distance(lat0, lon0, lat, lon):
    """Bearing (degrees from north) and distance (nm) from one point to another; fine over tens of nm."""
    dlat = (lat - lat0) * 60.0
    dlon = (lon - lon0) * 60.0 * math.cos(math.radians(lat0))
    return (math.degrees(math.atan2(dlon, dlat)) + 360) % 360, math.hypot(dlat, dlon)


def km(a, b):
    """Great-circle distance in km between two (lat, lon) points."""
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


def parse(r, home=None):
    """A feed record -> {"hex", "callsign", "reg", "type", "lat", "lon", "alt" (ft, 0 on the ground), "ground", "gs" (kt),
    "track", "rate" (ft/min), "squawk", "age" (s since its position)} plus "brg" and "dst" (nm) from home when given.
    None without a position."""
    if r.get("lat") is None or r.get("lon") is None:
        return None
    alt = r.get("alt_baro")
    ground = alt == "ground"
    a = {"hex": r.get("hex", ""), "callsign": (r.get("flight") or "").strip() or r.get("r") or r.get("hex", ""),
         "reg": r.get("r") or "", "type": r.get("t") or "", "lat": r["lat"], "lon": r["lon"],
         "alt": 0 if ground else (alt if isinstance(alt, (int, float)) else None), "ground": ground,
         "gs": r.get("gs"), "track": r.get("track"), "category": r.get("category"), "type_name": (r.get("desc") or "").title(), "rate": r.get("baro_rate"), "squawk": r.get("squawk") or "",
         "age": r.get("seen_pos") or 0.0}
    if home:
        a["brg"], a["dst"] = bearing_distance(home[0], home[1], a["lat"], a["lon"])
    return a


def around(lat, lon, nm=25):
    """Aircraft within nm of a point, nearest first (parse()d). Raises Unavailable."""
    nm = max(1, min(250, int(nm)))
    raw = _ask("point", ("point", round(lat, 3), round(lon, 3), nm), lat=round(lat, 4), lon=round(lon, 4), nm=nm)
    out = [a for a in (parse(r, (lat, lon)) for r in raw) if a]
    return sorted((a for a in out if a["dst"] <= nm), key=lambda a: a["dst"])


def by_callsign(callsign):
    """The aircraft flying as this callsign anywhere (parse()d), the freshest if several, or None if no receiver hears
    it. Raises Unavailable."""
    cs = "".join(callsign.split()).upper()
    raw = _ask("callsign", ("callsign", cs), cs=cs)
    hits = [a for a in (parse(r) for r in raw if (r.get("flight") or "").strip().upper() == cs) if a]
    return min(hits, key=lambda a: a["age"]) if hits else None


# ---- lookups that change slowly: cached for hours, done in the background so a scene never waits --------------------
def _background(kind, key, fn, ttl_ok=6 * 3600, ttl_miss=1800):
    """fn(key)'s answer if known; otherwise starts it in the background and returns None for now."""
    now = time.time()
    with _lock:
        hit = _lookups.get((kind, key))
        if hit and hit[0] > now:
            return hit[1]
        if (kind, key) in _inflight:
            return hit[1] if hit else None
        _inflight.add((kind, key))

    def work():
        try:
            val, ttl = fn(key), None
            ttl = ttl_ok if val else ttl_miss
        except Exception:
            val, ttl = None, 60                               # could not ask: try again soon
        with _lock:
            _lookups[(kind, key)] = (time.time() + ttl, val)
            _inflight.discard((kind, key))
    threading.Thread(target=work, daemon=True).start()
    return hit[1] if hit else None


def _standing_csv(path):
    with urllib.request.urlopen(urllib.request.Request(f"{STANDING}/{path}", headers=UA), timeout=10) as r:
        return list(csv.DictReader(io.StringIO(r.read().decode("utf-8-sig"))))


def _airport_rows(prefix):
    return _standing_csv(f"airports/schema-01/{prefix[0]}/{prefix}.csv")


def _airport(icao):
    rows = _background("airports", icao[:2], _airport_rows, ttl_ok=7 * 86400)
    if rows is None:
        return None
    row = next((a for a in rows if a.get("ICAO") == icao), None)
    try:
        return {"icao": icao, "iata": row.get("IATA") or "", "name": row["Name"], "city": row.get("Location") or "",
                "lat": float(row["Latitude"]), "lon": float(row["Longitude"])} if row else None
    except (KeyError, ValueError):
        return None


def airport(icao):
    """{"icao", "iata", "name", "city", "lat", "lon"} for an ICAO code, or None (unknown, or not looked up yet)."""
    return _airport(icao) if icao and len(icao) == 4 else None


def _route(callsign):
    try:
        d = _get(f"https://api.adsbdb.com/v0/callsign/{callsign}")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    fr = (d.get("response") or {})
    fr = fr.get("flightroute") if isinstance(fr, dict) else None
    if not fr:
        return None
    o, de = fr.get("origin") or {}, fr.get("destination") or {}
    if not o.get("iata_code") or not de.get("iata_code"):
        return None
    pick = lambda a: {"iata": a["iata_code"], "icao": a.get("icao_code") or "", "name": a.get("name") or "",
                      "city": a.get("municipality") or "", "lat": a.get("latitude"), "lon": a.get("longitude")}
    return {"origin": pick(o), "dest": pick(de), "airline": (fr.get("airline") or {}).get("name") or "",
            "flight": fr.get("callsign_iata") or ""}


LOW_FT = 8000            # below this a plane on a route is climbing out of its origin or coming down at its destination
NEAR_END_KM = 200        # ... so it is within this of one of them


def _off_path_km(o, d, p):
    """How far p is from the great circle through o and d (lat, lon), km."""
    def bearing(a, b):
        la, lb, dl = math.radians(a[0]), math.radians(b[0]), math.radians(b[1] - a[1])
        return math.atan2(math.sin(dl) * math.cos(lb), math.cos(la) * math.sin(lb) - math.sin(la) * math.cos(lb) * math.cos(dl))
    return abs(math.asin(math.sin(km(o, p) / 6371) * math.sin(bearing(o, p) - bearing(o, d)))) * 6371


def plausible(a, o, d):
    """Whether aircraft a, where it is, can be flying from o to d (lat, lon). The free route tables go stale (the airline
    gives the flight number to another route), so a route that does not fit is dropped rather than shown."""
    p, direct = (a["lat"], a["lon"]), km(o, d)
    if km(o, p) + km(p, d) > 1.3 * direct + 300:                    # far beyond one end
        return False
    if _off_path_km(o, d, p) > max(200, 0.12 * direct):             # well off to one side (winds move a long flight a bit)
        return False
    alt = a.get("alt")
    return not (alt is not None and alt < LOW_FT and min(km(o, p), km(d, p)) > NEAR_END_KM)


def route(a):
    """{"origin", "dest", "airline", "flight"} for aircraft a from adsbdb, or None (unknown, not looked up yet, or one
    that cannot be this plane's: see plausible())."""
    if not a.get("callsign") or a["callsign"] == a.get("hex"):
        return None
    r = _background("route", a["callsign"], _route)
    if not r:
        return None
    o, d = r["origin"], r["dest"]
    if None not in (o["lat"], d["lat"]) and not plausible(a, (o["lat"], o["lon"]), (d["lat"], d["lon"])):
        return None
    return r


def status():
    with _lock:
        return {n: {"error": s["error"], "retry_in_s": max(0, round(s["retry_at"] - time.time()))} for n, s in _src.items()}
