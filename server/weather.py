"""Rain radar for the weather app: RainViewer's composite radar tiles drawn as a 128x64 map centred on home, over its land,
coast and rivers.

RainViewer (api.rainviewer.com, free, no key, attribution required) serves a radar composite every 10 minutes, with about
two hours of history and no forecast. It is reflectivity (how much rain), not Doppler velocity (how the rain is moving). Its
free tiles stop at zoom 7 (about 760 m per pixel here), so a panel pixel of KM_PER_PX = 1 km is a little coarser than the data.

The map is rendered on the server as one image (sea, coast, rivers and rain) and sent to the panel as an `image` asset,
`wx/radar`. The land, coast and rivers around home are files made by server/mapdata.py; without them (no home yet, or
they are still being made) the map is rain alone.
"""
import hashlib
import io
import json
import math
import struct
import threading
from concurrent.futures import ThreadPoolExecutor
import time
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image, ImageFilter

import config
import mapdata

ROOT = Path(__file__).resolve().parent.parent
ASSET_ID = "wx/radar"
ASSET_FILE = ROOT / "assets" / "lwi" / "wx" / "radar.lwi"
SEA = (0, 18, 48)                                                  # everything in the window that is not land
UA = {"User-Agent": "pixelbricks/0.1 (personal LED display)"}
API = "https://api.rainviewer.com/public/weather-maps.json"
W, H = 128, 64
KM_PER_PX = 1.0          # 128 x 64 km: the whole of Greater London with room around it
ZOOM = 7                 # the highest zoom RainViewer's free tiles allow
INDEX_TTL_S = 120

_lock = threading.Lock()
_index = {"at": 0.0, "frames": [], "host": ""}
_tiles = {}              # (path, x, y) -> RGBA image
_state = {"frame": None, "hash": None, "time": None}


def _get(url, timeout=8):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def frames():
    """([(unix time, path)] of the radar frames RainViewer has, oldest first, and the tile host), cached for two minutes."""
    with _lock:
        if _index["frames"] and time.time() - _index["at"] < INDEX_TTL_S:
            return list(_index["frames"]), _index["host"]
    d = json.loads(_get(API))
    fr = [(f["time"], f["path"]) for f in d["radar"]["past"]]
    with _lock:
        _index.update(at=time.time(), frames=fr, host=d["host"])
    return fr, d["host"]


def _tile(host, path, x, y):
    key = (path, x, y)
    with _lock:
        if key in _tiles:
            return _tiles[key]
    # {path}/256/{z}/{x}/{y}/{colour}/{smooth}_{snow}.png ; the only colour scheme left is Universal Blue (2)
    im = Image.open(io.BytesIO(_get(f"{host}{path}/256/{ZOOM}/{x}/{y}/2/1_0.png"))).convert("RGBA")
    with _lock:
        if len(_tiles) > 64:
            _tiles.clear()
        _tiles[key] = im
    return im


def _merc(lat, lon):
    """Web-mercator pixel coordinates at ZOOM for a latitude / longitude."""
    n = 256 * 2 ** ZOOM
    x = (lon + 180) / 360 * n
    y = (1 - math.log(math.tan(math.radians(lat)) + 1 / math.cos(math.radians(lat))) / math.pi) / 2 * n
    return x, y


def _panel_to_latlon(px, py):
    """Latitude / longitude of a point on the panel (panel coordinates in pixels, home at the centre)."""
    lat0, lon0 = config.home()
    north = (H / 2 - py) * KM_PER_PX
    east = (px - W / 2) * KM_PER_PX
    lat = lat0 + north / 111.19
    return lat, lon0 + east / (111.19 * math.cos(math.radians(lat0)))


def _band(a):
    """LED colour for a radar echo from its alpha: RainViewer's colour table gets more opaque as the rain gets heavier."""
    if a < 35:
        return (0, 30, 70)
    if a < 70:
        return (0, 70, 190)
    if a < 110:
        return (0, 140, 255)
    if a < 150:
        return (0, 210, 190)
    if a < 255:
        return (0, 230, 60)
    return (255, 220, 0)


_lines = {}


def _line_pixels(file):
    """A map outline (list of lat/lon polylines in `file`) as polylines in panel pixels, cached (per file version and home)."""
    if file is None:
        return []
    lat0, lon0 = config.home()
    key = (file, file.stat().st_mtime, lat0, lon0)
    if key not in _lines:
        ways = json.loads(file.read_text())["ways"]
        kx, ky = 111.19 * math.cos(math.radians(lat0)), 111.19
        _lines[key] = [[(W / 2 + (lon - lon0) * kx / KM_PER_PX, H / 2 - (lat - lat0) * ky / KM_PER_PX) for lat, lon in w] for w in ways]
    return _lines[key]


def _draw_lines(px, file, colour, not_on=None):
    """Draw the polylines in file; not_on (a mask, e.g. the sea) is left alone."""
    mask = not_on.load() if not_on is not None else None
    for pts in _line_pixels(file):
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            steps = int(max(abs(bx - ax), abs(by - ay))) + 1
            for s in range(steps + 1):
                x, y = round(ax + (bx - ax) * s / steps), round(ay + (by - ay) * s / steps)
                if 0 <= x < W and 0 <= y < H and not (mask and mask[x, y]):
                    px[x, y] = colour


_sea = {"mask": None, "key": None}


def _sea_mask():
    """128x64 'L' image, 255 where the pixel is sea (not land), from the land polygons; None without them. Cached.
    Rasterised at 4x and averaged, so a coast pixel is sea only if more than half of it is."""
    land_file = mapdata.path("land")
    if land_file is None:
        return None
    lat0, lon0 = config.home()
    key = (land_file.stat().st_mtime, lat0, lon0)
    if _sea["key"] != key:
        from PIL import ImageDraw
        d = json.loads(land_file.read_text())
        polys = d["polygons"]
        kx, ky = 111.19 * math.cos(math.radians(lat0)), 111.19
        S = 4
        m = Image.new("L", (W * S, H * S), 0)
        dr = ImageDraw.Draw(m)
        pix = lambda ring: [((W / 2 + (lon - lon0) * kx / KM_PER_PX) * S, (H / 2 - (lat - lat0) * ky / KM_PER_PX) * S) for lat, lon in ring]
        for poly in polys:
            dr.polygon(pix(poly["outer"]), fill=255)
            for hole in poly["holes"]:
                dr.polygon(pix(hole), fill=0)
        for lake in d.get("lakes", []):             # water again, its islands land again
            dr.polygon(pix(lake["outer"]), fill=0)
            for island in lake["holes"]:
                dr.polygon(pix(island), fill=255)
        land = m.resize((W, H), Image.BOX)
        _sea.update(mask=land.point(lambda v: 255 if v < 128 else 0), key=key)
    return _sea["mask"]


def _to565(rgb):
    r, g, b = rgb
    c = ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)
    return c


def _tile_range():
    """(first x, last x, first y, last y) of the radar tiles the map covers."""
    corners = [_merc(*_panel_to_latlon(x, y)) for x in (0, W) for y in (0, H)]
    xs, ys = [int(c[0] // 256) for c in corners], [int(c[1] // 256) for c in corners]
    return min(xs), max(xs), min(ys), max(ys)


def _fetch_tiles(host, paths):
    """Get the tiles of these frames a few at a time (one after another, a new location took ten seconds on a slow link)."""
    x0, x1, y0, y1 = _tile_range()
    wanted = [(host, path, x, y) for path in paths for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]
    with ThreadPoolExecutor(4) as pool:
        for job in [pool.submit(_tile, *a) for a in wanted]:
            job.exception()                  # a failed one is asked for again when its frame is drawn


def render(host, path):
    """128x64 RGB image: sea, coast in grey, rivers in dim blue, rain over it. Fetches the few tiles it needs."""
    x0, x1, y0, y1 = _tile_range()
    mosaic = Image.new("RGBA", ((x1 - x0 + 1) * 256, (y1 - y0 + 1) * 256))
    for tx in range(x0, x1 + 1):
        for ty in range(y0, y1 + 1):
            mosaic.paste(_tile(host, path, tx, ty), ((tx - x0) * 256, (ty - y0) * 256))
    out = Image.new("RGB", (W, H), (0, 0, 0))
    px = out.load()
    sea = _sea_mask()                              # sea first, then the coast, then the river over it, then rain over all
    if sea is not None:
        sm = sea.load()
        for j in range(H):
            for i in range(W):
                if sm[i, j]:
                    px[i, j] = SEA
    _draw_lines(px, mapdata.path("coast"), (60, 60, 60))
    # a river stops where its estuary meets the sea (on the sea or beside it): the coastline outlines the estuary from there
    near_sea = sea.filter(ImageFilter.MaxFilter(3)) if sea is not None else None
    _draw_lines(px, mapdata.path("rivers"), (0, 50, 110), not_on=near_sea)
    src = mosaic.load()
    for j in range(H):
        for i in range(W):
            mx, my = _merc(*_panel_to_latlon(i + 0.5, j + 0.5))
            a = src[int(mx - x0 * 256), int(my - y0 * 256)][3]
            if a >= 20:
                px[i, j] = _band(a)
    return out


def lwi(img):
    """LWI1 blob. A pixel that is exactly black is transparent on the panel, which is right for dry, river-free ground."""
    data = b"".join(struct.pack("<H", _to565(img.getpixel((x, y)))) for y in range(img.height) for x in range(img.width))
    return b"LWI1" + struct.pack("<HH", img.width, img.height) + data


FRAMES = 13              # all the history RainViewer keeps: two hours at 10 minute steps
_assets = {}             # (map key, frame time) -> (asset id, hash)
MAP_REV = 4              # bump when the base map or colours change so cached frames are redrawn
_worker = {"thread": None}
_wake = threading.Event()
_shown = {"home": None, "frames": [], "trying": None, "since": 0.0}   # the set on show, and the home being drawn
MAP_WAIT_S = 120         # after a move, how long to wait for the new map before drawing without it


def _map_key():
    """Short name for what the frames are drawn around: home, and its map files (built a little after a move). Frames
    drawn for anything else are stale. None with no home set."""
    try:
        lat, lon = config.home()
    except config.NotConfigured:
        return None
    parts = [f"{lat:.3f},{lon:.3f}"]
    for kind in ("land", "coast", "rivers"):
        f = mapdata.path(kind)
        parts.append(str(f.stat().st_mtime) if f else "-")
    return hashlib.sha1(" ".join(parts).encode()).hexdigest()[:6]


def _frame_asset(t, host, path):
    """Render one frame to assets/lwi/wx/t<time>...lwi (once) and return (asset id, content hash)."""
    key = _map_key()
    with _lock:
        hit = _assets.get((key, t))
    if hit:
        return hit
    blob = lwi(render(host, path))
    asset_id = f"wx/t{t}r{MAP_REV}-{key}"
    f = ROOT / "assets" / "lwi" / f"{asset_id}.lwi"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(blob)
    entry = (asset_id, hashlib.sha1(blob).hexdigest()[:8])
    with _lock:
        _assets[(key, t)] = entry
    return entry


def _prune(keep):
    """Delete the frames not in keep (asset ids): out of RainViewer's two hour window, or drawn for another home or map."""
    with _lock:
        stale = [k for k, v in _assets.items() if v[0] not in keep]
        gone = [_assets.pop(k)[0] for k in stale]
    for asset_id in gone:
        try:
            (ROOT / "assets" / "lwi" / f"{asset_id}.lwi").unlink()
        except OSError:
            pass


def _home():
    try:
        return config.home()
    except config.NotConfigured:
        return None


def _draw_set():
    """One pass of the background renderer: draw every frame there is, then show them all at once. (Showing each as it
    was ready restarted the panel's loop again and again, with older times appearing as it went.) Returns how long to
    wait before the next pass."""
    home = _home()
    if home != _shown["trying"]:
        _shown.update(trying=home, since=time.time())
    if home is None:
        return 30
    # just moved: the new place's map is being built (a download the first time), so wait for it rather than draw twice
    if home != _shown["home"] and not all(mapdata.path(k) for k in ("land", "coast", "rivers")) \
            and time.time() - _shown["since"] < MAP_WAIT_S:
        return 0.5
    fr, host = frames()
    ready, key = [], _map_key()
    with _lock:
        drawn = {t for k, t in _assets if k == key}
    _fetch_tiles(host, [path for t, path in fr[-FRAMES:] if t not in drawn])
    for t, path in fr[-FRAMES:]:
        try:
            ready.append((t, *_frame_asset(t, host, path)))
        except Exception:
            pass                                 # that one is tried again next pass
    if not ready or _home() != home or _map_key() != key:
        return 2
    before = {f[1] for f in _shown["frames"]}
    with _lock:
        _shown.update(home=home, frames=ready)
    _prune(before | {f[1] for f in ready})       # the set just replaced is kept a pass longer: the panel may be fetching it
    return 30


def _keep_rendered():
    """Background loop: whenever a new radar frame appears or the location changes, draw a new set."""
    while True:
        try:
            wait = _draw_set()
        except Exception:
            wait = 30
        if wait < 30:
            time.sleep(wait)
        else:
            _wake.wait(wait)
        _wake.clear()


def rendered_frames():
    """[(frame time, asset id, hash)] oldest first: the whole set for the current home, or [] while the first one for it
    is being drawn. Starts the background renderer if needed."""
    with _lock:
        started = _worker["thread"] is not None and _worker["thread"].is_alive()
    if not started:
        th = threading.Thread(target=_keep_rendered, daemon=True, name="radar-frames")
        _worker["thread"] = th
        th.start()
    home = _home()
    with _lock:
        ready = list(_shown["frames"]) if home and _shown["home"] == home else []
    if home != _shown["trying"]:                 # just moved: start now, not in half a minute
        _wake.set()
    return ready


FORECAST_URL = ("https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&minutely_15=precipitation"
                "&forecast_minutely_15=20&timezone={tz}")
RAIN_MM_PER_15 = 0.1     # a quarter hour counts as rainy from this much rain (mm); Open-Meteo reports in steps of 0.1
FORECAST_H = 4
_forecast = {"at": 0.0, "slots": None}


def _only_for(cache, place, **empty):
    """Empty a cache that was filled for somewhere else (the location changed)."""
    with _lock:
        if cache.get("place") != place:
            cache.update(at=0.0, place=place, **empty)


def forecast_slots():
    """[(start time 'HH:MM', mm in that quarter hour)] for the next four hours from Open-Meteo (free, no key), cached 10 minutes."""
    _only_for(_forecast, (config.home(), config.timezone().key), slots=None, iso=None)
    with _lock:
        if _forecast["slots"] is not None and time.time() - _forecast["at"] < 600:
            return _forecast["slots"]
    lat, lon = config.home()
    d = json.loads(_get(FORECAST_URL.format(lat=lat, lon=lon, tz=urllib.parse.quote(config.timezone().key, safe=""))))["minutely_15"]
    # in the location's time zone, like the times asked for (the Mac's own zone may differ); includes the quarter hour we are in
    from datetime import datetime
    now = datetime.fromtimestamp(time.time() - 15 * 60, config.timezone()).strftime("%Y-%m-%dT%H:%M")
    kept = [(t, mm) for t, mm in zip(d["time"], d["precipitation"]) if t >= now and mm is not None][:FORECAST_H * 4]
    slots = [(t[11:16], mm) for t, mm in kept]
    with _lock:
        _forecast.update(at=time.time(), slots=slots, iso=kept)
    return slots


def forecast_series():
    """[(start epoch seconds, mm in that quarter hour)] from Open-Meteo, the same data as forecast_slots() with full times."""
    from datetime import datetime
    forecast_slots()
    with _lock:
        iso = list(_forecast.get("iso") or [])
    tz = config.timezone()
    return [(datetime.strptime(t, "%Y-%m-%dT%H:%M").replace(tzinfo=tz).timestamp(), mm) for t, mm in iso]


# Met Office Weather DataHub, Site-Specific hourly forecast (free plan: 360 calls a day; cached 20 minutes = 72 a day).
MO_KEY_FILE = config.DIR / "metoffice_sitespecific_key"
MO_URL = "https://data.hub.api.metoffice.gov.uk/sitespecific/v0/point/hourly?latitude={lat}&longitude={lon}"
MO_TTL_S = 20 * 60
_mo = {"at": 0.0, "rows": None, "error": None}


def metoffice_hourly():
    """[(step epoch seconds, rain rate mm/h, chance of rain %)] at the top of each hour from the Met Office, or None if there has
    never been an answer. After a failure the last good rows are kept and the call is retried after two minutes."""
    from datetime import datetime, timezone
    _only_for(_mo, config.get("home"), rows=None, error=None)
    with _lock:
        age = time.time() - _mo["at"]
        if _mo["rows"] is not None and age < MO_TTL_S or _mo["error"] and age < 120:
            return _mo["rows"]
    try:
        lat, lon = config.home()
        req = urllib.request.Request(MO_URL.format(lat=lat, lon=lon), headers={**UA, "apikey": MO_KEY_FILE.read_text().strip()})
        with urllib.request.urlopen(req, timeout=10) as r:
            series = json.load(r)["features"][0]["properties"]["timeSeries"]
        rows = [(datetime.strptime(x["time"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc).timestamp(),
                 x["precipitationRate"], x["probOfPrecipitation"]) for x in series]
        with _lock:
            _mo.update(at=time.time(), rows=rows, error=None)
    except Exception as e:
        with _lock:
            _mo.update(at=time.time(), error=type(e).__name__)
    with _lock:
        return _mo["rows"]


def forecast_text():
    """One short line on rain in the next four hours, or None if the forecast is unavailable."""
    try:
        slots = forecast_slots()
    except Exception:
        with _lock:
            slots = _forecast["slots"]
        if slots is None:
            return None
    if not slots:
        return None
    wet = [mm >= RAIN_MM_PER_15 for _, mm in slots]
    if not any(wet):
        return "Dry for 4h"
    if wet[0]:
        end = next((t for (t, _), w in zip(slots, wet) if not w), None)
        return f"Rain until {end}" if end else "Rain for 4h+"
    return f"Rain from {slots[wet.index(True)][0]}"


# Met Office Land Observations: hourly readings from a weather station, past 48 hours. Only stations answer (a geohash with no station
# is a 404), so this is a fixed station near home rather than a lookup by position: config "metoffice": {"obs_station"}.
OBS_KEY_FILE = config.DIR / "metoffice_landobs_key"
OBS_TTL_S = 30 * 60                  # 48 calls a day of the 360 allowed
OBS_MAX_AGE_S = 90 * 60              # a reading more than this much older than the frame is not shown for it
_obs = {"at": 0.0, "rows": None, "error": None}


def observed_temps():
    """[(reading time epoch, temperature C)] oldest first from the Met Office station, or None if there has never been an answer.
    Cached 30 minutes; after a failure the last good rows are kept and the call is retried after two minutes."""
    from datetime import datetime, timezone
    _only_for(_obs, config.section("metoffice").get("obs_station"), rows=None, error=None)
    with _lock:
        age = time.time() - _obs["at"]
        if _obs["rows"] is not None and age < OBS_TTL_S or _obs["error"] and age < 120:
            return _obs["rows"]
    try:
        req = urllib.request.Request(f"https://data.hub.api.metoffice.gov.uk/observation-land/1/{config.section('metoffice')['obs_station']}",
                                     headers={**UA, "apikey": OBS_KEY_FILE.read_text().strip()})
        with urllib.request.urlopen(req, timeout=10) as r:
            d = json.load(r)
        rows = sorted((datetime.strptime(o["datetime"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp(), o["temperature"])
                      for o in d if o.get("temperature") is not None)
        with _lock:
            _obs.update(at=time.time(), rows=rows, error=None)
    except Exception as e:
        with _lock:
            _obs.update(at=time.time(), error=type(e).__name__)
    with _lock:
        return _obs["rows"]


def _readings():
    """Measured temperatures near home: the Met Office station's (UK, with its key and a station set), else the nearest
    National Weather Service station's (US, no key)."""
    if OBS_KEY_FILE.exists() and config.section("metoffice").get("obs_station"):
        return observed_temps()
    import nws
    return nws.observed_temps()


def temp_at(t):
    """The temperature (C) of the latest reading at or before time t, if it is no more than 90 minutes older than t, else None."""
    rows = _readings()
    best = None
    for rt, temp in rows or []:
        if rt <= t:
            best = (rt, temp)
    return best[1] if best and t - best[0] <= OBS_MAX_AGE_S else None


def preview_png():
    """The current map as an image (for looking at it without the panel)."""
    fr, host = frames()
    return render(host, fr[-1][1])
