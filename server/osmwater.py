"""Sea, lakes and river lines from OpenStreetMap, as served by OpenFreeMap's vector tiles (free, no key). Only the
tiles' "water" and "waterway" layers are read, with a small reader for the Mapbox Vector Tile format (protobuf), so nothing new needs installing.

    water(west, south, east, north, clip) -> [{"outer": [[lat, lon], ...], "holes": [...], "river": True for river surfaces}]
    river_lines(points) -> [({names}, [(lon, lat), ...])] in the tiles around the points [(lon, lat)]
"""
import gzip
import json
import math
import urllib.request

INDEX = "https://tiles.openfreemap.org/planet"      # names the current tile set
ZOOM = 9                                            # a tile is some tens of km: finer than the 1 km map needs
RIVER_ZOOM = 11                                     # river lines: at zoom 9 and 10 the tiles leave pieces of them out
UA = {"User-Agent": "pixelbricks/0.1 (map setup)"}


def _get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        b = r.read(8_000_000)
    return gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b


def _varint(b, i):
    n = shift = 0
    while True:
        c = b[i]
        n |= (c & 0x7f) << shift
        i += 1
        if c < 0x80:
            return n, i
        shift += 7


def _fields(b):
    """(field number, value) for each field of a protobuf message: an int, or the bytes of a nested one."""
    i = 0
    while i < len(b):
        key, i = _varint(b, i)
        kind = key & 7
        if kind == 0:
            v, i = _varint(b, i)
        elif kind == 2:
            n, i = _varint(b, i)
            v, i = b[i:i + n], i + n
        elif kind in (1, 5):
            n = 8 if kind == 1 else 4
            v, i = b[i:i + n], i + n
        else:
            raise ValueError("not a vector tile")
        yield key >> 3, v


def _paths(geometry):
    """The lines or rings of a feature, [(x, y)] in tile units, from its packed drawing commands."""
    nums, i = [], 0
    while i < len(geometry):
        v, i = _varint(geometry, i)
        nums.append(v)
    paths, x, y, i = [], 0, 0, 0
    while i < len(nums):
        cmd, count = nums[i] & 7, nums[i] >> 3
        i += 1
        if cmd == 7:                                # close a ring: nothing to add
            continue
        for _ in range(count):                      # move to (1) or line to (2): zig-zag encoded steps
            dx, dy = nums[i], nums[i + 1]
            i += 2
            x += (dx >> 1) ^ -(dx & 1)
            y += (dy >> 1) ^ -(dy & 1)
            if cmd == 1:
                paths.append([])
            paths[-1].append((x, y))
    return paths


def _value(b):
    for field, v in _fields(b):
        return v.decode("utf-8", "replace") if field == 1 else v
    return None


def _layer(tile, name):
    """(extent, [(properties, geometry type, geometry)]) of one layer of the tile."""
    for field, layer in _fields(tile):
        if field != 3:
            continue
        items = list(_fields(layer))
        if next((v for f, v in items if f == 1), b"") != name:
            continue
        keys = [v.decode() for f, v in items if f == 3]
        values = [_value(v) for f, v in items if f == 4]
        out = []
        for feature in (v for f, v in items if f == 2):
            parts = dict(_fields(feature))
            tags, i, props = parts.get(2, b""), 0, {}
            while i < len(tags):
                k, i = _varint(tags, i)
                val, i = _varint(tags, i)
                props[keys[k]] = values[val]
            out.append((props, parts.get(3), parts.get(4, b"")))
        return next((v for f, v in items if f == 5), 4096), out
    return 4096, []


def _water_polygons(tile):
    """(extent, [([outer ring, hole, ...], is river surface)]) of the tile's lasting, open-air water."""
    extent, features = _layer(tile, b"water")
    polys, river = [], []
    for props, kind, geometry in features:
        if kind != 3 or props.get("intermittent") == 1 or props.get("brunnel") == "tunnel":
            continue
        for ring in _paths(geometry):
            if len(ring) < 3:
                continue
            area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:] + ring[:1]))
            if area > 0:                            # an outline; the other way round is an island in the one before
                polys.append([ring])
                river.append(props.get("class") == "river")
            elif polys:
                polys[-1].append(ring)
    return extent, list(zip(polys, river))


def _tiles(zoom):
    """(tile x of a longitude, tile y of a latitude, the tile (x, y) fetched, (x, y, extent, point) -> (lon, lat))."""
    template = json.loads(_get(INDEX))["tiles"][0]
    n = 2 ** zoom
    tx = lambda lon: int((lon + 180) / 360 * n)
    ty = lambda lat: int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)

    def lonlat(x, y, extent, p):
        lon = (x + p[0] / extent) / n * 360 - 180
        return lon, math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + p[1] / extent) / n))))
    return tx, ty, lambda x, y: _get(template.format(z=zoom, x=x % n, y=y)), lonlat


def river_lines(points):
    """The river lines in the tiles around the points (within about 3 km): [({its names}, [(lon, lat), ...])]."""
    tx, ty, tile, lonlat = _tiles(RIVER_ZOOM)
    wanted = {(tx(lon + dx), ty(lat + dy)) for lon, lat in points for dx in (-.04, 0, .04) for dy in (-.03, 0, .03)}
    out = []
    for x, y in sorted(wanted):
        extent, features = _layer(tile(x, y), b"waterway")
        for props, kind, geometry in features:
            if kind != 2 or props.get("class") != "river" or props.get("brunnel") == "tunnel":
                continue
            names = {props.get(k) for k in ("name", "name_en", "name:latin")} - {None, ""}
            out += [(names, [lonlat(x, y, extent, p) for p in path]) for path in _paths(geometry) if len(path) > 1]
    return out


def water(west, south, east, north, clip):
    """The water in the box. clip(ring, (w, s, e, n)) cuts a closed ring to a rectangle (mapdata's)."""
    tx, ty, tile, lonlat = _tiles(ZOOM)
    out = []
    for x in range(tx(west), tx(east) + 1):
        for y in range(ty(north), ty(south) + 1):
            extent, polys = _water_polygons(tile(x, y))
            box = (0, 0, extent, extent)            # tiles overlap a little: cut each to its own square
            def ll(p):
                lon, lat = lonlat(x, y, extent, p)
                return [round(lat, 5), round(lon, 5)]
            for poly, river in polys:
                rings = [clip(r, box) for r in poly]
                if len(rings[0]) >= 3:
                    out.append({"outer": [ll(p) for p in rings[0]], "holes": [[ll(p) for p in r] for r in rings[1:] if len(r) >= 3]})
                    if river:
                        out[-1]["river"] = True
    return out
