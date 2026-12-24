# Plugins: apps, tabs and endpoints

Everything you add to the LED wall is a plugin: files in a directory that the server watches. Nothing needs a restart;
save a file and it is live within a couple of seconds.

## Where plugins live

The server loads `server/apps/` (the built-in apps), then each directory listed under `"extra"` in
`~/.config/pixelbricks/config.json`, in order. An extra directory (a *root*) can hold:

```
my-wall/
  apps/        one Python file per app (or group of apps)
  plugins/     one directory per phone-app tab or set of endpoints
  lib/         helper modules your apps and plugins import (on the import path, hot-reloaded)
```

```json
{ "extra": ["~/my-wall"] }
```

A relative path is relative to the repo. `examples/` is a root with one of each part: copy it to start.

`server/show.json` lists what the phone app offers: an app name shows that app and its variants (`"weather"` shows
`weather` and `weather/...`), a plugin directory's name shows its tab or preview box. Edit it to choose. A root can carry
its own `show.json`, which replaces it (the last root that has one wins), so add your own apps and tabs there:

```json
["weather", "planes", "flight", "off", "setup", "my-app", "my-tab"]
```

## Apps

An app is a function that returns a **scene**: the list of things the panel should draw. The panel does the drawing and
runs animations itself (scrolling text, blinking, countdowns). The server only sends a new scene when the picture
changes. See `docs/SCENE_PROTOCOL.md` for every node type.

```python
# my-wall/apps/hello.py
def hello():
    return {"v": 1, "bg": "#000000", "nodes": [
        {"id": "hi", "type": "text", "x": 2, "y": 2, "font": "small", "text": "Hello!", "color": "#ff9600"},
    ]}

APPS = {"hello": hello}          # "name": function; "hello/big" would be a variant, shown under "hello"
TTL = {"hello": 10}              # optional: rebuild every 10 s (default 5)
```

What a module may define:

| Name | What it does |
|---|---|
| `APPS = {"name": fn}` | the apps; `fn()` returns a scene dict |
| `TTL = {"name": seconds}` | how often the scene is rebuilt |
| `CAN_RESTORE = {"name": fn}` | `fn()` returns False when the night schedule should not bring the app back in the morning (it has nothing left to show) |
| `STATUS = {"label": fn}` | rows for the Device tab's Feeds card: `fn()` returns `[{"label", "state": "good" / "warn" / "bad" / None, "text"}]` |

**Errors are safe.** If an app raises, the panel keeps the last good picture, and the Preview tab shows the traceback.
If an app needs a setting that isn't there, raise `config.NotConfigured("Set X on the Setup tab")`. The panel then shows
that message instead of a picture.

**Helpers from the server** (`import scene as sb`, `import config`):
- `sb.text_width(font, text)`: the exact width in pixels with the panel's own fonts, for laying text out;
- `config.home()`, `config.timezone()`, `config.section("name")`: settings from config.json.

## Phone-app tabs

A plugin directory with a `plugin.json` adds a tab to the phone app, a panel under the preview, or both:

```
my-wall/plugins/hello/
  plugin.json   {"title": "Hello", "order": 50, "html": "tab.html", "scripts": ["hello.js"], "styles": ["style.css"]}
  tab.html      the tab's content (no <main>: the shell makes it)
  hello.js      its code
  style.css     its styles
  routes.py     its server endpoints (optional)
```

| `plugin.json` key | Meaning |
|---|---|
| `title` | the tab's name |
| `order` | position among the plugin tabs (Preview is always first, Device last) |
| `html` | the tab's content; leave it out for a plugin without a tab |
| `preview_html` | content placed under the preview's app chips (e.g. controls for one app) |
| `scripts`, `styles` | loaded once, after every plugin's HTML is in the page |

The scripts are plain browser scripts. `PixelbricksUI` gives them:

| Name | What it is |
|---|---|
| `PixelbricksUI.tab(id, {show})` | register the tab; `show()` runs each time it is opened |
| `PixelbricksUI.onApp(fn)` | `fn(appName)` whenever the preview's app list refreshes (to show or hide a `preview_html` panel) |
| `PixelbricksUI.app` | the app being previewed |
| `$`, `api(path)`, `store`, `esc`, `dur`, `row`, `askToken()` | the shell's helpers: query, fetch JSON, local storage, HTML escaping, durations, a `<dt>/<dd>` row, ask for the API token |
| `authApi(path, opts)` | fetch JSON with the API token: asks for it once, keeps it on the device, asks again if it is rejected; resolves to null if the prompt is cancelled, throws with the server's `{"error"}` message on failure |

The shell's styles cover cards (`.card`), buttons (`.btn`, `.btn.ghost`), chip rows (`.chips`, `.chip`), lists
(`.assets`, `.pick`, `.events`), `dl` tables and `.dim`, `.small`, `.good`, `.warn` and `.bad`.

A link to `/#hello` (or `/#hello/anything`) opens the tab.

## Endpoints

`routes.py` in a plugin directory adds HTTP endpoints:

```python
from pixelbricks import HttpError, Response, Route
import pixelbricks

def get(req):                       # req.query, req.match (the pattern's groups), req.json(), req.raw(), req.ip
    return {"count": 1}             # a dict or list is sent as JSON

def bump(req):
    if req.json().get("by", 1) < 0:
        raise HttpError(400, "no going backwards")     # sent as {"error": "..."} with that status
    pixelbricks.invalidate("hello")     # rebuild the hello app's scene now
    pixelbricks.log_event("Hello bumped")                  # a line in the Device tab's Events
    return {"ok": True}

ROUTES = [
    Route("GET", r"^/api/hello$", get),
    Route("POST", r"^/api/hello$", bump),   # anything but GET needs the API token (auth=False to open it)
]
```

Return `Response(bytes, "image/png")` for anything that isn't JSON. `quiet=True` keeps a route that is polled every
second out of the server log.

The phone sends the token as `Authorization: Bearer <token>`; `PixelbricksUI.authApi` does that for you
(`examples/plugins/hello/hello.js` shows the same thing written out).

## Publishing yours

If you share a plugin, say where anything you copied came from (a comment at the top of the file), and include the
licence of any font or data it ships with.

## App settings

An app can have its own settings: `SETTINGS = {"my-app": [section, ...]}` next to `APPS`. The phone app then shows a
"Settings" link under the app. A section is

```python
{"title": "What you can see", "note": "...",
 "section": "my-app",                      # where the fields are saved: config.section("my-app")
 "fields": [{"name": "from", "label": "Direction", "type": "choice", "choices": ["N", "E", "S", "W"]},
            {"name": "max_up", "label": "Degrees up", "type": "number", "min": 0, "max": 90, "default": 60},
            {"name": "airport", "label": "Also show airport", "type": "text", "max": 4, "default": "e.g. LCY"}],
 "keys": {"my_api_key": "API key"}}        # secrets: files in the config directory, shown only as set or not
```

A field left empty is removed from the section, so read it with your own fallback. A `number` is kept within `min` and
`max`; `text` takes letters and digits only, up to `max` of them, and is saved in capitals; `default` is only the hint
shown in the empty box.

## The map

`weather.draw_map(image, sea, shore, river, km=, cx=, cy=)` draws the water and rivers around home on a 128 x 64 PIL
image, in your colours, at `km` kilometres a pixel with home at pixel (`cx`, `cy`). The weather map and the flight
radar both use it. It draws nothing until the map for home has been built.

## Weather sources

The weather app gets warnings and temperatures for the US itself (National Weather Service). Other places come from a
**weather source module**: a `lib/weather_NAME.py` in any root, each providing any of

- `warnings()`: `[{"level": "RED" | "AMBER" | "YELLOW", "label": "Flood Warning", "from": epoch or None,
  "to": epoch or None, "active": bool}]` (or `"types": ["RAIN"]` in place of `"label"`);
- `temps()`: `[(epoch, °C)]` measured near home, oldest first, or `None`;
- `hourly()`: `[(epoch, mm per hour, chance of rain %)]`, or `None`;
- `SETUP`: `{"title", "note", "keys": {file name: label}, "shown": fn}`, a section of the weather app's settings (its keys).

A source returns nothing when it has nothing for where the panel is. The repo ships `modules/uk-metoffice/` (the UK);
each folder in `modules/` is a root that is always loaded.
