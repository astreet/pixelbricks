"""Where a position is, in words: "southern Greenland", "the North Atlantic", "the Bay of Biscay".

From Natural Earth (public domain) 1:50m countries and marine areas, fetched the first time they are needed. A country big
enough for it gets a part ("north-eastern Kazakhstan", from where the point lies in the bounding box of the piece of the
country it is in); small ones are named plainly. Over water the smallest named sea, gulf, bay or ocean containing the
point is used. Somewhere in neither (the marine areas do not cover every last bit of ocean) gives None: nothing is made up.
"""
import threading
import time

import mapdata

BIG_DEG = 6.0            # a piece at least this many degrees across (in that direction) gets a part of it named
NAMES = {                # Natural Earth's short names that read badly in a sentence
    "United States of America": "the US", "United Kingdom": "the UK", "Dem. Rep. Congo": "DR Congo",
    "Central African Rep.": "the Central African Republic", "Netherlands": "the Netherlands", "Philippines": "the Philippines",
    "Bahamas": "the Bahamas", "Bosnia and Herz.": "Bosnia and Herzegovina", "Dominican Rep.": "the Dominican Republic",
    "S. Sudan": "South Sudan", "Eq. Guinea": "Equatorial Guinea", "W. Sahara": "Western Sahara", "Solomon Is.": "the Solomon Islands",
    "Falkland Is.": "the Falklands", "Fr. S. Antarctic Lands": "the French Southern Lands", "N. Cyprus": "Northern Cyprus",
    "United Arab Emirates": "the UAE", "Faeroe Is.": "the Faroe Islands", "Cayman Is.": "the Cayman Islands",
}
RETRY_S = 600
_data = {"countries": None, "seas": None, "loading": False, "failed_at": 0.0}
_lock = threading.Lock()


def _pieces(geom):
    """[(outer ring, [holes])] of a Polygon or MultiPolygon, rings as [(lon, lat)]."""
    polys = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]
    return [(p[0], p[1:]) for p in polys]


def _bbox(ring):
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    return min(xs), min(ys), max(xs), max(ys)


def _load():
    try:
        countries = []
        for f in mapdata._source("ne_50m_admin_0_countries")["features"]:
            name = f["properties"]["NAME"]
            for outer, holes in _pieces(f["geometry"]):
                countries.append((NAMES.get(name, name), _bbox(outer), outer, holes))
        seas = []
        for f in mapdata._source("ne_50m_geography_marine_polys")["features"]:
            name = f["properties"].get("name")
            if not name or not f.get("geometry"):
                continue
            name = name.title() if name.isupper() else name     # "INDIAN OCEAN" -> "Indian Ocean"
            if name.startswith(("North ", "South ")) and name.endswith(" Ocean"):
                name = name[:-6]                                   # "the North Atlantic": shorter, and how it is said
            for outer, holes in _pieces(f["geometry"]):
                b = _bbox(outer)
                seas.append(("the " + name, b, outer, holes, (b[2] - b[0]) * (b[3] - b[1])))
        seas.sort(key=lambda s: s[4])                              # smallest first: the most specific name wins
        _data.update(countries=countries, seas=seas)
    except Exception as e:
        print(f"places: {type(e).__name__}: {e}", flush=True)
        _data["failed_at"] = time.time()
    finally:
        _data["loading"] = False


def _inside(lon, lat, ring):
    """Even-odd rule point in polygon."""
    hit = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / (yj - yi) + xi:
            hit = not hit
        j = i
    return hit


def _in_piece(lon, lat, bbox, outer, holes):
    return (bbox[0] <= lon <= bbox[2] and bbox[1] <= lat <= bbox[3] and _inside(lon, lat, outer)
            and not any(_inside(lon, lat, h) for h in holes))


def _part(lon, lat, bbox):
    """'northern', 'south-eastern', 'central' ... from where the point is in the piece's bounding box; '' if too small."""
    w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
    ns = ew = ""
    if h >= BIG_DEG:
        f = (lat - bbox[1]) / h
        ns = "south" if f < 1 / 3 else "north" if f > 2 / 3 else ""
    if w >= BIG_DEG:
        f = (lon - bbox[0]) / w
        ew = "west" if f < 1 / 3 else "east" if f > 2 / 3 else ""
    if not (h >= BIG_DEG or w >= BIG_DEG):
        return ""
    if ns and ew:
        return f"{ns}-{ew}ern"
    if ns or ew:
        return f"{ns or ew}ern"
    return "central"


def describe(lat, lon):
    """The place's name, or None if the point is in no named area, or the data is still being fetched (the first time)."""
    with _lock:
        if _data["seas"] is None:
            if not _data["loading"] and time.time() - _data["failed_at"] > RETRY_S:
                _data["loading"] = True
                threading.Thread(target=_load, daemon=True, name="places").start()
            return None
    for name, bbox, outer, holes in _data["countries"]:
        if _in_piece(lon, lat, bbox, outer, holes):
            part = _part(lon, lat, bbox)
            if part and name.startswith("the "):
                return f"the {part} {name[4:]}"
            return f"{part} {name}".strip()
    for name, bbox, outer, holes, _ in _data["seas"]:
        if _in_piece(lon, lat, bbox, outer, holes):
            return name
    return None
