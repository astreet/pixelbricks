# The flight tracker's screens with a made-up flight, drawn by the simulator: the details page, the globe page in each of
# its styles, the other phases, and the radar's card when the plane can be seen from home. Run by tests/e2e.py
# (HOME = its config). Nothing here asks the network: logos, airline names, places and positions are stood in for.
import json
import pathlib
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "server"), str(ROOT / "server/apps")]
import adsb  # noqa: E402
import aeroapi  # noqa: E402
import airline_logos  # noqa: E402
import config  # noqa: E402
import places  # noqa: E402
import radar_routes  # noqa: E402
import flight  # noqa: E402

aeroapi.KEY_FILE = pathlib.Path(tempfile.mkdtemp()) / "no-key"          # never the real key
airline_logos.lookup = lambda callsign: None
radar_routes._airline = lambda callsign: "Test Air"
ring = [(-180, 20), (-130, 20), (-130, 66), (-180, 66)]
places._data.update(countries=[], seas=[("the North Pacific", (-180, 20, -130, 66), ring, [], 1)])
assert places.describe(45, -150) == "the North Pacific" and places.describe(0, 0) is None

now = time.time()
airport = lambda iata, city, name, lat, lon: {"iata": iata, "city": city, "name": name, "lat": lat, "lon": lon, "icao": ""}
state = {
    "ident": "TE117", "fixes": [], "pos": {"t": now, "lat": 47.0, "lon": -150.0, "alt": 36000, "gs": 490},
    "track": [[now - 3600, 48.0, -130.0, 36000, 490], [now, 47.0, -150.0, 36000, 490]],
    "flight": {"ident": "TE117", "callsign": "TST117", "type": "B789", "reg": "N-TEST",
               "origin": airport("SEA", "Seattle", "Seattle-Tacoma Intl", 47.45, -122.31),
               "dest": airport("NRT", "Tokyo", "Narita Intl", 35.76, 140.39),
               "off": now - 7200, "on": None, "out": now - 8000, "est_on": now + 3 * 3600 + 720, "sched_on": None,
               "est_out": None, "sched_out": now - 8000},
}
sim = ROOT / "sim" / "out" / "sim"
out = pathlib.Path(tempfile.mkdtemp())


def draw(name, scene, at_ms=100):
    f = out / f"{name}.json"
    f.write_text(json.dumps(scene))
    if sim.exists():
        r = subprocess.run([str(sim), str(f), str(out / f"{name}.png"), str(at_ms * 30 // 1000)], capture_output=True, text=True)
        assert r.returncode == 0, f"{name}: {r.stderr}"


words = lambda scene: " | ".join(n.get("text", "") for n in scene["nodes"])
scene = flight.tracker_scene(state, now)
assert "Over the North Pacific" in words(scene) and "36,000ft 490kt" in words(scene) and "787-9" in words(scene), words(scene)
globes = [n for n in scene["nodes"] if n["type"] == "globe"]
period = flight.DETAIL_MS + flight.GLOBE_MS
assert len(globes) == 7 and scene["loop_ms"] == 7 * period
draw("details", scene)
for k in range(len(globes)):
    draw(f"globe{k}", scene, k * period + flight.DETAIL_MS + flight.GLOBE_MS // 2)

before = dict(state, pos=None, track=[], flight=dict(state["flight"], off=None, out=None, sched_out=now + 3600))
lines = [t for t, _ in flight.status_lines(before, now)]
assert lines[0].startswith("Departs ") and lines[1].startswith("at Seattle"), lines
draw("before", flight.tracker_scene(before, now))
landed = dict(state, flight=dict(state["flight"], on=now - 600))
assert flight.status_lines(landed, now)[0][0].startswith("Landed "), flight.status_lines(landed, now)
draw("landed", flight.tracker_scene(landed, now))

# overhead: the radar's card instead, and not once it is far off
home = config.home()
near = dict(state, pos=dict(state["pos"], lat=home[0], lon=home[1]))
flight.planecard.window = lambda: None            # no window set, whatever this config says
adsb.by_callsign = lambda cs: {"hex": "a", "callsign": cs, "type": "B789", "type_name": "Boeing 787-9", "lat": home[0] + 0.001,
                               "lon": home[1], "alt": 8000, "gs": 250, "rate": -500, "track": 90, "ground": False, "age": 1}
card = flight.seen_from_home(near)
assert card and "Overhead" in words(card), card and words(card)
draw("overhead", card)
assert flight.seen_from_home(state) is None
print("flight screens: ok", out)
