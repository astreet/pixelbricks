# The flight radar's screens with made-up planes, drawn by the simulator: the overhead card, the card with a window
# set, and the map with and without a window. Also which plane gets a card. Run by tests/e2e.py (HOME = its config).
import json
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "server"), str(ROOT / "server/apps")]
import planes  # noqa: E402

plane = {"hex": "a", "callsign": "ASA12", "type": "B739", "type_name": "Boeing 737-900", "alt": 8200, "gs": 287, "rate": -900,
         "dst": 0.8, "brg": 260, "track": 10, "ground": False}
low = dict(plane, hex="b", dst=6.0, alt=4000)
route = {"origin": "SFO", "dest": "SEA", "airline": "Alaska Airlines", "flight": "AS12"}
window = (225.0, 90.0, 5.0, 60.0)          # SW to NW

# routes: FlightAware's flight that is in the air now; without a key, or for a private plane, nothing is asked
import radar_routes  # noqa: E402
import aeroapi  # noqa: E402
# never the real key or cache, whoever runs this: a lookup costs money
nowhere = pathlib.Path(tempfile.mkdtemp())
aeroapi.KEY_FILE, radar_routes.CACHE = nowhere / "no-key", nowhere / "routes.json"
flying = {"actual_off": "2026-01-01T10:00:00Z", "actual_on": None, "ident_iata": "AS12", "origin": {"code_iata": "SFO"},
          "destination": {"code_iata": "SEA"}}
landed = dict(flying, actual_on="2026-01-01T12:00:00Z", origin={"code_iata": "JFK"})
assert radar_routes.parse({"flights": [landed, flying]}) == {"origin": "SFO", "dest": "SEA", "flight": "AS12"}
assert radar_routes.parse({"flights": [landed]}) is None and radar_routes.parse(None) is None
assert radar_routes.lookup("ASA12")[1] == radar_routes.NO_KEY
assert radar_routes.lookup("N123AB")[1] == radar_routes.UNKNOWN

assert planes.pick([low], None) is None, "a low plane far off is not overhead"
assert planes.pick([plane, low], None)["hex"] == "a", "the one overhead"
assert planes.pick([low], window)["hex"] == "b", "in the window"
assert planes.pick([dict(low, brg=90)], window) is None, "behind you"

screens = {"card": planes.card_scene(plane, route, [plane, low]), "window": planes.card_scene(low, None, [plane, low], window, radar_routes.NO_KEY),
           "map": planes.radar_scene([plane, low], [("SEA", 23.0, 190.0)], 26.0),
           "map-window": planes.radar_scene([plane, low], [], 30.0, window)}
with tempfile.TemporaryDirectory() as d:
    for name, scene in screens.items():
        f = pathlib.Path(d, name + ".json")
        f.write_text(json.dumps(scene))
        out = sys.argv[1] + "/" + name + ".png" if len(sys.argv) > 1 else str(f.with_suffix(".png"))
        subprocess.run([str(ROOT / "sim/out/sim"), str(f), out, "0"], check=True, capture_output=True)
print("ok")
