#!/bin/sh
# Renderer checks: animation timing, countdowns, motion and looping must come out exactly as specified (each compares
# two renders that must match). In a private checkout with the old tube board, also: the scene renderer must reproduce
# that board pixel for pixel.
# Usage: sim/test_golden.sh
set -e
cd "$(dirname "$0")"
./build.sh system:find out/_warm.png >/dev/null
fail=0
T=../private/samples/sim
if [ -f $T/tube.json ] && [ -f ../private/firmware/ui/TubeBoard.cpp ]; then
  for name in tube tube-disrupted tube-suspended; do
    PYTHONPATH=../server python3 ../private/lib/tube.py scene $T/$name.json > out/$name.scene.json
    ./out/sim $T/$name.json out/$name.old.png 0
    ./out/sim out/$name.scene.json out/$name.new.png 0
    if cmp -s out/$name.old.png out/$name.new.png; then echo "PASS $name"; else echo "FAIL $name"; fail=1; fi
  done
fi
# Animation continuity: replacing a scene with an identical one (new scene) must not restart scrolling text.
python3 - <<'PY'
import json
base = {"v": 1, "bg": "#000000", "nodes": [
    {"id": "t", "type": "text", "x": 0, "y": 0, "w": 128, "font": "small", "overflow": "scroll", "mode": "bounce",
     "speed_px_s": 12, "pause_ms": 500, "text": "A line of text that is much too long to fit in the box on the panel", "color": "#ff9600"}]}
json.dump(base, open("out/cont_a.json", "w"))
json.dump({**base}, open("out/cont_b.json", "w"))
PY
./out/sim out/cont_a.json out/cont_fresh.png 150          # one scene running for 5 s
./out/sim out/cont_a.json out/cont_reload.png 150 out/cont_b.json 90   # same scene replaced at 3 s: phase must continue
./out/sim out/cont_a.json out/cont_restart.png 60          # what a restart at 3 s would look like (offset after 2 s)
if cmp -s out/cont_fresh.png out/cont_reload.png && ! cmp -s out/cont_reload.png out/cont_restart.png; then echo "PASS animation continuity"; else echo "FAIL animation continuity"; fail=1; fi
# Countdown and velocity: they must match the equivalent static scenes at the same moment.
python3 - <<'PY'
import json
def scene(nodes, **kw): return {"v": 1, "bg": "#000000", "nodes": nodes, **kw}
cd = {"id": "c", "type": "countdown", "x": 2, "y": 2, "font": "small", "fmt_unused": 0, "text": "In view in {n}s", "color": "#ffdc00",
      "target_ms": 1000017000, "done_text": "now"}
txt = lambda t: {"id": "c", "type": "text", "x": 2, "y": 2, "font": "small", "text": t, "color": "#ffdc00"}
json.dump(scene([cd], now_ms=1000000000), open("out/t_cd.json", "w"))
json.dump(scene([txt("In view in 17s")]), open("out/t_cd0.json", "w"))
json.dump(scene([txt("In view in 7s")]), open("out/t_cd10.json", "w"))
json.dump(scene([txt("now")]), open("out/t_cdz.json", "w"))
mv = {"id": "m", "type": "rect", "x": 10, "y": 5, "w": 6, "h": 3, "fill": "#ff9600", "vx_px_s": 10, "vy_px_s": 2}
json.dump(scene([mv]), open("out/t_mv.json", "w"))
json.dump(scene([{**mv, "x": 30, "y": 9, "vx_px_s": 0, "vy_px_s": 0}]), open("out/t_mv2.json", "w"))
PY
./out/sim out/t_cd.json out/t_a.png 0;   ./out/sim out/t_cd0.json out/t_b.png 0
./out/sim out/t_cd.json out/t_c.png 300; ./out/sim out/t_cd10.json out/t_d.png 0
./out/sim out/t_cd.json out/t_e.png 600; ./out/sim out/t_cdz.json out/t_f.png 0
./out/sim out/t_mv.json out/t_g.png 60;  ./out/sim out/t_mv2.json out/t_h.png 0
if cmp -s out/t_a.png out/t_b.png && cmp -s out/t_c.png out/t_d.png && cmp -s out/t_e.png out/t_f.png; then echo "PASS countdown (17s, 7s, then done text)"; else echo "FAIL countdown"; fail=1; fi
if cmp -s out/t_g.png out/t_h.png; then echo "PASS velocity (10,2 px/s for 2 s = +20,+4)"; else echo "FAIL velocity"; fail=1; fi
# Sub-pixel anchor and scene age: a node anchored at x=10.4 moving 10 px/s, whose position was computed 0.5 s before the scene
# arrived, must sit where round(10.4 + 10*0.5) = 15 puts it, i.e. exactly like a static node at x=10+5.
python3 - <<'PY'
import json
mv = {"id": "m", "type": "rect", "x": 10, "y": 5, "w": 6, "h": 3, "fill": "#ff9600", "vx_px_s": 10, "xf": 0.4}
json.dump({"v": 1, "bg": "#000000", "now_ms": 5000000, "built_ms": 4999500, "nodes": [mv]}, open("out/t_age.json", "w"))
json.dump({"v": 1, "bg": "#000000", "nodes": [{**mv, "x": 15, "vx_px_s": 0, "xf": 0}]}, open("out/t_age2.json", "w"))
PY
./out/sim out/t_age.json out/t_i.png 0; ./out/sim out/t_age2.json out/t_j.png 0
if cmp -s out/t_i.png out/t_j.png; then echo "PASS scene age + sub-pixel anchor"; else echo "FAIL scene age + sub-pixel anchor"; fail=1; fi
# Looping visibility: with loop_ms 1000, a node shown for [0,500) and one for [500,1000) take turns, and the loop repeats.
python3 - <<'PY'
import json
a = {"id": "a", "type": "rect", "x": 4, "y": 4, "w": 8, "h": 8, "fill": "#ff9600"}
b = {"id": "b", "type": "rect", "x": 20, "y": 4, "w": 8, "h": 8, "fill": "#00ff96"}
sc = lambda nodes, **kw: {"v": 1, "bg": "#000000", "nodes": nodes, **kw}
json.dump(sc([{**a, "show_ms": [0, 500]}, {**b, "show_ms": [500, 1000]}], loop_ms=1000), open("out/t_loop.json", "w"))
json.dump(sc([a]), open("out/t_loopa.json", "w"))
json.dump(sc([b]), open("out/t_loopb.json", "w"))
PY
./out/sim out/t_loop.json out/t_l0.png 0;  ./out/sim out/t_loopa.json out/t_la.png 0
./out/sim out/t_loop.json out/t_l1.png 20; ./out/sim out/t_loopb.json out/t_lb.png 0
./out/sim out/t_loop.json out/t_l2.png 33
if cmp -s out/t_l0.png out/t_la.png && cmp -s out/t_l1.png out/t_lb.png && cmp -s out/t_l2.png out/t_la.png; then echo "PASS looping visibility (show_ms / loop_ms)"; else echo "FAIL looping visibility"; fail=1; fi
exit $fail
