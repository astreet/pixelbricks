"""Little aircraft silhouettes for the flight radar's sky strip, drawn by hand (server/art/plane_*.json: rows of pixels,
'.' off, facing right). Which one an aircraft gets goes by its ICAO type code."""
import json
from pathlib import Path

ART = Path(__file__).resolve().parent / "art"
FRAME_MS = 120          # one frame of an animated drawing (the helicopter's rotor)
SIZE_CLASS = {
    "jumbo": {"A388", "A124"},
    "wide": {"A332", "A333", "A339", "A359", "A35K", "A343", "A346", "B762", "B763", "B764", "B772", "B77L", "B77W",
             "B773", "B788", "B789", "B78X", "MD11", "B703"},
    "regional": {"E170", "E75L", "E75S", "E190", "E195", "E290", "E295", "DH8D", "DH8C", "AT72", "AT76", "AT75", "CRJ7",
                 "CRJ9", "CRJX", "BCS1", "SF34", "F100", "RJ85", "E135", "E145", "B190"},
    "light": {"C25A", "C25B", "C25C", "C56X", "C680", "PC24", "PC12", "GLF4", "GLF5", "GLF6", "F900", "F2TH", "CL35",
              "CL60", "LJ45", "E55P", "FA7X", "FA8X", "C172", "SR22", "TBM9"},
}
B747 = {"B741", "B742", "B743", "B744", "B748", "B74S", "B74R", "BLCF"}
HELICOPTERS = {"EC20", "EC30", "EC35", "EC45", "EC55", "EC75", "H160", "AS50", "AS55", "AS65", "AS32", "A109", "A119",
               "A139", "A169", "A189", "B06", "B407", "B412", "B429", "B505", "S76", "S92", "R22", "R44", "R66", "EXPL",
               "BK17", "G2CA"}


def kind(a):
    """The drawing for aircraft a."""
    t = a.get("type") or ""
    if a.get("category") == "A7" or t in HELICOPTERS:
        return "heli"
    if t in B747:
        return "747"
    return next((name for name, codes in SIZE_CLASS.items() if t in codes), "narrow")


def _frames(name):
    out = [json.loads((ART / f"plane_{name}.json").read_text())["rows"]]
    n = 2
    while (ART / f"plane_{name}_{n}.json").exists():
        out.append(json.loads((ART / f"plane_{name}_{n}.json").read_text())["rows"])
        n += 1
    return out


def size(name):
    rows = _frames(name)[0]
    return len(rows[0]), len(rows)


def nodes(name, x, y, color, flip=False):
    """Scene rects for the drawing with its top left at (x, y), mirrored when flying left."""
    frames, out = _frames(name), []
    for f, rows in enumerate(frames):
        for j, row in enumerate(rows):
            row = row[::-1] if flip else row
            i = 0
            while i < len(row):
                if row[i] == ".":
                    i += 1
                    continue
                k = i
                while k < len(row) and row[k] != ".":
                    k += 1
                n = {"id": f"plane{f}.{j}.{i}", "type": "rect", "x": x + i, "y": y + j, "w": k - i, "h": 1, "fill": color}
                if len(frames) > 1:
                    n["show_ms"], n["show_period_ms"] = [f * FRAME_MS, (f + 1) * FRAME_MS], len(frames) * FRAME_MS
                out.append(n)
                i = k
    return out
