# Writing an app

An app is a Python function that returns a scene: a list of things for the panel to draw. Save the file and the app is
in the phone app's preview within a couple of seconds; press **Show on panel** to put it on the panel. No restart, no
reflash.

## 1. Make a home for your code

Keep your apps outside this repo, so `git pull` never clashes with them:

```sh
mkdir -p ~/my-panel
cp -r examples/apps examples/plugins examples/show.json ~/my-panel/
```

Then tell the server about it, in `~/.config/pixelbricks/config.json` (keep what is already there):

```json
{ "extra": ["~/my-panel"] }
```

Within a few seconds the preview's app list has `hello`. (The copied `plugins/hello` also adds a Hello tab to the phone
app, which shows how a tab and its endpoint fit together. Delete it if you don't want it.)

`show.json` lists what the phone app offers. **A new app stays hidden until its name is in it** (yours replaces
`server/show.json`, so it names the built-in apps you want to keep too).

## 2. Change something

Open `~/my-panel/apps/hello.py`, change `GREETING`, and save. Watch the preview: the new text is there a moment later.
If the code raises, the preview shows the traceback, and the panel keeps the last good picture.

## 3. Draw your own

```python
import time
import config            # the server's helpers (the server puts them on the import path for every app)
import scene as sb

def big_clock():
    now = config.clock(time.time())                      # "18:05", or "6:05PM" with a 12-hour clock
    w = sb.text_width("large", now)                      # exact width with the panel's own font
    return {"v": 1, "bg": "#000000", "nodes": [
        {"id": "t", "type": "text", "x": (128 - w) // 2, "y": 20, "font": "large", "text": now, "color": "#00d2ff"},
        {"id": "bar", "type": "rect", "x": 2, "y": 60, "w": 124 * time.localtime().tm_sec // 59, "h": 2, "fill": "#ff9600"},
    ]}

APPS = {"clock": big_clock}
TTL = {"clock": 1}       # rebuild every second (the panel only redraws when the picture changes)
```

Save it as `~/my-panel/apps/clock.py`, and add `"clock"` to `~/my-panel/show.json`.

**The screen** is 128 x 64 pixels; x grows to the right, y down. **Colours** are `#rrggbb`. LEDs are bright, so dark
colours vanish: lift the brightness and keep the hue.

**Fonts:** `tiny` (3 x 5), `small` (5 x 7, 6 px per character), `medium` (bold, about 13 px tall) and `large` (bold,
about 17 px). Measure with `sb.text_width(font, text)`, never by counting characters.

**Things to draw:**
- `text`: give it `w` and `"overflow": "scroll"`, and a line too long for its box scrolls on the panel itself;
- `rect`, `line`, `image`;
- `marquee`: endless scrolling text;
- `countdown`: ticks on the panel with no server traffic;
- `dim`: darkens what is under it, for text over a picture;
- `globe`: a spinning Earth with routes.
- **Properties on any node:** `blink`, and `show_ms` for slides that take turns.

[SCENE_PROTOCOL.md](SCENE_PROTOCOL.md) has them all, and the `demo/*` apps show each one (hidden until you add `"demo"` to your
`show.json`).

**Layout:** a 2 px margin and 2 px gaps make a 128 x 64 screen look deliberate. [DESIGN.md](DESIGN.md) has the rules the
built-in apps follow.

## 4. Get data

Fetch in your app, but not every time it is called: cache what you fetch, and ask a free service no more often than its
data changes. Settings come from `config`:
- `config.home()` (lat, lon);
- `config.timezone()`;
- `config.units()` (`temp`, `clock`, `distance`);
- `config.section("my-app")` for your own settings in config.json.

For anything the app cannot draw without, raise `config.NotConfigured("Set X on the Setup tab")`. The panel then shows
that message.

```python
import json, time, urllib.request

_cache = {"at": 0, "data": None}

def data():
    if time.time() - _cache["at"] > 600:                  # at most every 10 minutes
        with urllib.request.urlopen("https://example.com/thing.json", timeout=10) as r:
            _cache.update(at=time.time(), data=json.load(r))
    return _cache["data"]
```

Real apps do the fetching on a background thread, so the scene never waits on the network: see `server/weather.py`
and `server/adsb.py`.

## 5. Add to the phone app

A directory under `plugins/` with a `plugin.json` adds a tab, or a box under the preview, with its own endpoints. See
[PLUGINS.md](PLUGINS.md) and the `hello` example.

## Changing the panel itself

Only needed to change how the panel draws:
1. Edit `firmware/lib/scene/`.
2. Rebuild the simulator with `sim/build.sh`, draw a scene with `sim/out/sim scene.json out.png 0`, and run
   `sim/test_golden.sh`.
3. Publish it with `server/scripts/publish_firmware.sh`. Your panel installs it over Wi-Fi within seconds; it is signed
   with your Mac's key, and a build that fails to start is rolled back by itself.
