"""The weather map's land, coastline, lakes and rivers around home: Natural Earth's 1:10m data (public domain), cut down to the
map's 128 x 64 km window.

Each file in server/data/map/ records the home it was made for, and the weather map only uses a file made for the
current home: after a move it draws no coast at all rather than another place's. The setup page rebuilds them when the
location changes; by hand: python3 server/mapdata.py. The sources (about 27 MB) are downloaded once into
server/data/geo/src/.
"""
import json
import math
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402

OUT = config.DATA / "map"
SRC = config.DATA / "geo" / "src"
NE = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.2/geojson/{}.geojson"
SOURCES = {"land": "ne_10m_land", "coast": "ne_10m_coastline", "rivers": "ne_10m_rivers_lake_centerlines"}
# Lakes are water like the sea (filled and outlined). The world file has the big ones only; the regional ones add the
# rest where Natural Earth has them.
LAKES = ("ne_10m_lakes", "ne_10m_lakes_north_america", "ne_10m_lakes_europe")
HALF_W_KM, HALF_H_KM, MARGIN_KM = 64, 32, 20     # the map's window, and what is kept beyond it
MATCH_KM = 1.0                                   # a file made for a home within this distance is still right
RIVER_NEAR_KM = 15       # a river is drawn only if it passes this close to home: a far one is just a stray line on the panel
RULES = 3                # bump when what goes into the files changes: the server then rebuilds them when it starts


def path(kind):
    """The file for kind ("land", "coast", "rivers") if it was made for the current home, else None."""
    f = OUT / f"{kind}.json"
    try:
        lat, lon = config.home()
        c = json.loads(f.read_text())["centre"]
    except (OSError, ValueError, KeyError, config.NotConfigured):
        return None
    dy = (c[0] - lat) * 111.19
    dx = (c[1] - lon) * 111.19 * math.cos(math.radians(lat))
    return f if math.hypot(dx, dy) <= MATCH_KM else None


def _source(name):
    f = SRC / f"{name}.geojson"
    if not f.exists():
        SRC.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(NE.format(name), headers={"User-Agent": "pixelbricks/0.1 (map setup)"})
        with urllib.request.urlopen(req, timeout=120) as r:
            data = r.read()
        json.loads(data)                     # a whole file, not an error page or a cut-off download
        tmp = f.with_suffix(".tmp")
        tmp.write_bytes(data)
        tmp.replace(f)
    return json.loads(f.read_text())


def _box(lat, lon):
    dlat = (HALF_H_KM + MARGIN_KM) / 111.19
    dlon = (HALF_W_KM + MARGIN_KM) / (111.19 * math.cos(math.radians(lat)))
    return lon - dlon, lat - dlat, lon + dlon, lat + dlat          # west, south, east, north


def _clip_ring(ring, box):
    """Sutherland-Hodgman clip of a closed ring [(lon, lat)] to the box."""
    w, s, e, n = box
    def run(pts, inside, cross):
        out = []
        for i, cur in enumerate(pts):
            prev = pts[i - 1]
            if inside(cur):
                if not inside(prev):
                    out.append(cross(prev, cur))
                out.append(cur)
            elif inside(prev):
                out.append(cross(prev, cur))
        return out
    vx = lambda x: lambda a, b: (x, a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0]))
    hy = lambda y: lambda a, b: (a[0] + (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]), y)
    pts = [tuple(p[:2]) for p in (ring[:-1] if ring[0] == ring[-1] else ring)]
    for inside, cross in ((lambda p: p[0] >= w, vx(w)), (lambda p: p[0] <= e, vx(e)),
                          (lambda p: p[1] >= s, hy(s)), (lambda p: p[1] <= n, hy(n))):
        if not pts:
            break
        pts = run(pts, inside, cross)
    return pts


def _clip_line(line, box):
    """The parts of a polyline [(lon, lat)] that are in the box (a point either side of each part is kept, so lines run
    to the edge)."""
    w, s, e, n = box
    inside = [w <= p[0] <= e and s <= p[1] <= n for p in line]
    out, run = [], []
    for i, p in enumerate(line):
        near = inside[i] or (i > 0 and inside[i - 1]) or (i + 1 < len(line) and inside[i + 1])
        if near:
            run.append(p)
        elif run:
            out.append(run)
            run = []
    if run:
        out.append(run)
    return [r for r in out if len(r) > 1]


def _bbox_hits(coords, box):
    xs = [p[0] for p in coords]
    ys = [p[1] for p in coords]
    return not (max(xs) < box[0] or min(xs) > box[2] or max(ys) < box[1] or min(ys) > box[3])


def _km_from(line, lat, lon):
    """How close a polyline [(lon, lat)] comes to home, km."""
    kx, ky = 111.19 * math.cos(math.radians(lat)), 111.19
    pts = [((p[0] - lon) * kx, (p[1] - lat) * ky) for p in line]
    best = min((math.hypot(*p) for p in pts), default=math.inf)
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        dx, dy = bx - ax, by - ay
        if dx or dy:
            t = max(0, min(1, -(ax * dx + ay * dy) / (dx * dx + dy * dy)))
            best = min(best, math.hypot(ax + t * dx, ay + t * dy))
    return best


def _lines(f):
    g = f["geometry"]
    return g["coordinates"] if g["type"] == "MultiLineString" else [g["coordinates"]]


def _near_rivers(features, lat, lon):
    """The rivers that pass near home, whole: the data splits a river into pieces, and one near piece keeps them all."""
    rivers = [f for f in features if f["properties"].get("featurecla") == "River" and f["geometry"]]
    near = [f for f in rivers if min((_km_from(line, lat, lon) for line in _lines(f)), default=math.inf) <= RIVER_NEAR_KM]
    names = {f["properties"].get("name") for f in near} - {None, ""}
    return near + [f for f in rivers if f not in near and f["properties"].get("name") in names]


def outdated():
    """True if the current home has a map that was built by older rules."""
    for kind in SOURCES:
        f = path(kind)
        try:
            if f and json.loads(f.read_text()).get("rules") != RULES:
                return True
        except (OSError, ValueError):
            return True
    return False


def _ll(p):
    return [round(p[1], 5), round(p[0], 5)]      # files hold [lat, lon]


def build(log=print):
    """Cut land, coast and rivers for the current home and write them to server/data/map/."""
    lat, lon = config.home()
    box = _box(lat, lon)
    polys, coast, rivers = [], [], []
    for f in _source(SOURCES["land"])["features"]:
        g = f["geometry"]
        for poly in g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]:
            if not _bbox_hits(poly[0], box):
                continue
            rings = [_clip_ring(r, box) for r in poly]
            if len(rings[0]) >= 3:
                polys.append({"outer": [_ll(p) for p in rings[0]], "holes": [[_ll(p) for p in r] for r in rings[1:] if len(r) >= 3]})
    for kind, dest in (("coast", coast), ("rivers", rivers)):
        features = _source(SOURCES[kind])["features"]
        if kind == "rivers":
            features = _near_rivers(features, lat, lon)
        for f in features:
            if not f["geometry"]:
                continue
            for line in _lines(f):
                if _bbox_hits(line, box):
                    dest += [[_ll(p) for p in part] for part in _clip_line(line, box)]
    lakes = []
    for name in LAKES:
        for f in _source(name)["features"]:
            g = f["geometry"]
            if not g:
                continue
            for poly in g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]:
                if not _bbox_hits(poly[0], box):
                    continue
                rings = [_clip_ring(r, box) for r in poly]
                if len(rings[0]) >= 3:          # rings after the first are islands
                    lakes.append({"outer": [_ll(p) for p in rings[0]], "holes": [[_ll(p) for p in r] for r in rings[1:] if len(r) >= 3]})
                    for ring in poly:           # the shore, drawn like the coast
                        coast += [[_ll(p) for p in part] for part in _clip_line(ring, box)]
    OUT.mkdir(parents=True, exist_ok=True)
    src = "Natural Earth 1:10m {} (public domain), cut to the weather map around home"
    for kind, body in (("land", {"polygons": polys, "lakes": lakes}), ("coast", {"ways": coast}), ("rivers", {"ways": rivers})):
        f = OUT / f"{kind}.json"
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps({"source": src.format(SOURCES[kind][7:]), "centre": [lat, lon], "rules": RULES, **body}, separators=(",", ":")))
        tmp.replace(f)
    log(f"Weather map built: {len(polys)} land areas, {len(lakes)} lakes, {len(coast)} coast lines, {len(rivers)} rivers")


if __name__ == "__main__":
    build()
