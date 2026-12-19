# Scene protocol and widget library (draft for agreement)

Goal: the Mac runs the UI framework (React or similar), does data fetching and layout, and sends the panel a **scene**:
a flat list of absolutely positioned display primitives. The panel only renders primitives and runs a few local
animations. No framework runs on the device.

```
 data sources ──> Mac: app runtime (React/DSL) ──> layout (Yoga) ──> scene diff ──WebSocket──> panel
                      │                                                                          │
                      └── simulator (same C++ renderer) ── PNG preview / golden tests            └── renderer ──> HUB75
```

## Why this split
- The ESP32-S3 can't comfortably run React; the Mac can. Layout and logic are cheap there and change without reflashing.
- Local rendering keeps animations (tickers, blinking, sprites) smooth whatever the Wi-Fi does, keeps the last screen up if
  the Mac is down, and keeps traffic tiny (a patch is tens of bytes, not a 16 KB frame).
- The renderer is the same C++ code (Adafruit_GFX on a `GFXcanvas16`) that already runs in the simulator, so preview = panel.

## Measured constraints that shape the design
- Panel 128x64. Pushing a full frame with `draw_pixels` costs about 11.5 ms, so the renderer tracks **dirty rectangles**.
- Fixed frame loop (30 fps), buffer swap waits two refreshes (`Panel::beginFrame()`).
- Refresh vs colour depth vs motion (see `PLAN.md`): at the default 144 Hz, ~36 brightness steps per channel and
  imperceptible seam shear up to about 10 px/s. The device advertises `max_motion_px_s`; animations above it are clamped (except a node wholly inside one half of the panel, rows 0-31 or 32-63, which has no seam to shear and may move up to 30 px/s),
  and the server should not ask for them.
- Bitmap fonts only (no anti-aliased text at this size). Fonts live in firmware flash.

## Transport
- **WebSocket**, device -> Mac (`ws://<mac>:8099/ws`), JSON text frames. Mac can push at any time; device auto-reconnects
  with backoff. Binary frames carry assets. (Implemented as Server-Sent Events on `GET /stream` instead; see the end of this file.)
- **One channel, no versions.** Scenes reach the device only over the stream, which delivers them in order, so the newest one
  received is the one shown. There are no version numbers and no polling for scenes. The server sends a scene when the
  picture changes (and the current one as soon as a stream opens). The device reports its health separately (`/telemetry`, 204).
- LAN only. A shared token in `hello` stops accidental cross-talk; real auth is out of scope for now.

### Messages
Device -> Mac
- `hello {proto, fw, w, h, fps, max_motion_px_s, fonts:[ids], assets:[{id,hash}], free_heap}`
- `need_asset {id}`; `resync {}` if a patch cannot be applied; `log {level,msg}`

Mac -> Device
- `scene {bg, nodes:[...], loop_ms?}`: replaces everything
- `patch {ops:[...]}`: ops are `set {id, props}`, `add {id, node, before?}`, `remove {id}`, `move {id, before}`
- `asset {id, hash, kind}` followed by one binary frame
- `settings {brightness}` (clamped to the firmware cap; the device never exceeds `MAX_BRIGHTNESS`)
- `ping`

Unknown node types or props are ignored and reported with `log` (forward compatibility).

## Scene model
A node is `{id, type, x, y, w, h, ...props}`. Integers only, pixels, origin top-left. Z-order = list order. Layout (flexbox,
alignment, wrapping, centring) is computed on the Mac; the device never lays anything out. Colours are `"#rrggbb"` strings
or palette indices.

| type | props | notes |
|---|---|---|
| `rect` | `fill`, `border`, `radius` | filled or outlined; radius 0-3 |
| `line` | `x2,y2,color` | |
| `dim` | `x,y,w,h,amount` | translucent dark patch: darkens everything drawn before it inside the rect (`amount` 0 = unchanged, 1 = black; default 0.5). Older firmware skips unknown node types, so it simply shows no dimming |
| `text` | `font, text, color, align, valign, clip` | one font id, single line or pre-wrapped lines; clipped to the box |
| `marquee` | `font, text, color, speed_px_s, gap, dir, passes` (scrolling text, also `text` with overflow scroll: stop at the start after this many times through; 0 = for ever) | local scrolling; speed clamped to `max_motion_px_s`; pauses at ends optional |
| `image` | `asset, tint?` | RGB565 or 1/2/4-bit indexed with palette, optional transparent index |
| `sprite` | `asset, frames, fps, loop` | animated image: frame strip asset, local timing |
| `bar` | `value 0-1, fill, track` | progress / level |
| `clock` | `font, color, fmt, tz_offset_min` | **planned, not in the firmware yet** (an app draws the time as `text` for now): device-local time (`HH:MM`, `HH:MM:SS`...), ticking without server traffic |
| `countdown` | `font, color, target_epoch, fmt, done_text` | e.g. "3m" until a departure; recomputed locally each second |
| `globe` | `x,y` (centre), `w` (radius), `w_end` (radius at both ends of the turn, eased to `w` mid-way on a log scale), `from,to` (view centres, else the scene `globe` object's), `hold_ms`, `align` (`north` / `route`: the from->to great circle straight across, north nearer the top / `spin`: north up, turning `spin_deg` about the Earth's axis at a steady rate / `heading`: the way along the great circle towards `to` up, as the plane sees it), `clip` ([x0,y0,x1,y1]), `ocean`, `land` (fill colour for land, from a 0.25-degree land bitmap built from Natural Earth 1:50m countries, `firmware/lib/scene/Land.h`), `coast`, `coast_every` (2 = dotted), `rim` (colour, or false), `grid_deg`, `grid_color`, `limb` (fade lines towards the edge), `aa` (anti-aliased lines: a line between two pixels lights both in proportion, for smooth slow movement), `draw_on` (the flown track grows with the turn), `flown_color, ahead_color, mark_color, plane_color, plane_blink_on_ms, plane_blink_off_ms` | an orthographic Earth with built-in coastlines (Natural Earth 1:50m simplified to 0.2 degrees, `firmware/lib/scene/Coast.h`), drawn on the panel every frame, turning (eased) from `from` to `to` across its `show_ms` window, held still `hold_ms` at each end. What it shows is the scene-level `globe` object: `flown`, `ahead` ([[lat,lon],...], up to 240 each), `ahead_dotted`, `marks` (up to 4, 2x2, with `mark_labels` beside them, away from the other mark), `plane` (1 px), `plane_label` (beside it in the plane colour, off the route's line), `from`, `to`. Up to 12 globe nodes per scene share it, each its own style. Paths are drawn as given: split long legs on the server to follow the curve |
| `group` | `clip: true` | clips and offsets children; children are listed after it with `parent` |
| `blink` (prop) | `on_ms, off_ms` | available on any node |
| `show_period_ms` (prop) | ms | with `show_ms`: the window repeats every this many ms of the loop (a page shown between every slide without repeating its nodes) |
| `show_ms` (prop) | `[from, to]` | on any node: visible only while the scene's loop clock is in [from, to) ms. The loop clock is `(now - time the scene was loaded) mod loop_ms`, with `loop_ms` a scene-level field. Slides of a looping animation (the radar frames) are all in one scene, each shown in its own slice; no scene change per frame. A new scene with the same `loop_ms` carries on the running loop (a live update to a cycling screen does not send it back to its first slide); a different `loop_ms` starts it from 0. No `loop_ms`, or no `show_ms`, means always visible |
| `tween` (prop) | `prop, from, to, ms, ease` | limited to `x`, `y`, `w` for now, subject to the motion clamp |

Screen transitions (cut, wipe) are a device-side effect between scenes, not nodes. Fades are avoided: at ~5-bit colour depth
they band.

## Assets and fonts
- Fonts: built into firmware as `GFXfont`s, addressed by id (`5x7`, `tom-thumb`, ...). The Mac needs the metrics to lay text
  out, so a build step generates `fonts.json` (glyph advances, ascent/descent) from the same source files. The `hello`
  message lists installed fonts; a mismatch is an error on the Mac side, not a silent fallback.
- Images and sprites: converted on the Mac (quantised, dithered for the panel) and sent once; the device caches by
  `{id, hash}` in PSRAM and, later, flash (LittleFS) so they survive reboots. The Mac only resends on hash mismatch.
- Limits (initial): 256 nodes, 128 characters per text, 64 KB per asset, 2 MB asset cache.

## Division of responsibility
- **Mac:** everything about data: what to fetch, how often, when anything changed, and when to send a scene or patch.
- **Device:** everything real-time: panel scan (fixed at start-up, 144 Hz default), the 30 fps loop, dirty-rect redraws,
  animation clocks, and values derived only from time (`clock`, `countdown`). Time is set from the Mac in the first message
  after `hello` and kept on the board's RTC.
- Changing the panel refresh profile re-initialises the driver (brief blank), so it is a settings change, not per-frame.

## Device behaviour
- Renderer loop at 30 fps: advance animation clocks, mark dirty rects, redraw those regions into the canvas, push them,
  swap. A static scene draws nothing.
- Disconnect: keep showing the last scene; after `stale_after_s` (default 300) draw a small stale marker. Reconnect
  silently.
- Boot: show a built-in "connecting" screen until the first `scene` arrives. Brightness comes from NVS until the Mac sends one.

## Mac side
- A small **panel server** (launchd service) that owns the connection, hosts apps, schedules which app is on screen
  (rotation, priority interrupts such as a weather warning), fetches each app's data, re-renders on change and sends diffs.
- Apps are Python modules that return scenes (`server/apps/`, `docs/PLUGINS.md`), hot-reloaded when their file changes.
- The simulator binary renders any scene to PNG for previews and golden-image tests. The browser viewer becomes a view of
  the same scene.
