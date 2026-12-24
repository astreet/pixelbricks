# Scene protocol

The Mac does the data, the logic and the layout, and sends the panel a **scene**: a flat list of absolutely positioned
things to draw. The panel only draws them and runs a few animations of its own. The same C++ renderer
(`firmware/lib/scene/`) runs on the panel, in the Mac simulator and in the browser preview, so what you preview is what
the panel shows.

```
 data ──> Mac: apps (Python) ──> scene (JSON) ──> panel: renderer ──> LEDs
                                      └──> simulator (PNG) and browser preview (the same renderer)
```

Animations run on the panel, so they stay smooth whatever the Wi-Fi does, the last screen stays up if the Mac is away,
and a new scene is only sent when the picture changes.

## A scene

```json
{"v": 1, "bg": "#000000", "nodes": [
  {"id": "hi", "type": "text", "x": 2, "y": 2, "font": "small", "text": "Hello!", "color": "#ff9600"}
]}
```

| key | notes |
|---|---|
| `v` | 1 |
| `bg` | background colour |
| `nodes` | drawn in order: later ones are on top. At most 256 |
| `loop_ms` | the length of the scene's loop, for `show_ms`. A new scene with the same `loop_ms` carries the loop on; a different one starts it again |
| `globe` | what the `globe` nodes show (below) |
| `built_ms` | optional: when the positions were computed (epoch ms), so that moving nodes start where they should by now |
| `now_ms` | the server's clock; the server adds it, for countdowns |

Colours are `"#rrggbb"`. Coordinates are whole pixels from the top left of a 128 x 64 screen. Anything the panel does
not know (a node type, a property) is ignored.

## Nodes

Every node has `type`, `x`, `y`, and usually `id`: a node with the same `id` and content in the next scene keeps its
animation going (a scrolling line does not start over).

| type | properties | notes |
|---|---|---|
| `rect` | `w`, `h`, `fill`, `border` | filled, outlined or both |
| `line` | `x2`, `y2`, `color` | |
| `text` | `text`, `font`, `color`, `w`, `align`, `overflow` | see below |
| `marquee` | as `text`, plus `dir` (`left` / `right`), `gap` | a text that always scrolls, round and round |
| `image` | `asset`, `hash` | a picture up to 128 x 64, fetched by the panel (below) |
| `countdown` | `text`, `target_ms`, `done_text`, `font`, `color`, `w`, `align` | counts down on the panel: `{n}` in `text` is the seconds left until `target_ms` (epoch ms); then `done_text` |
| `dim` | `w`, `h`, `amount` | darkens what is under it (0 = unchanged, 1 = black; 0.5 if not given), for text over a picture |
| `globe` | `x`, `y` (centre), `w` (radius), more below | a turning Earth with coastlines and routes |

### Text

- Fonts: `tiny` (3 x 5), `small` (5 x 7, 6 px a character), `medium` and `large` (bold). Their exact widths are in
  `server/fonts.json`; `scene.text_width(font, text)` uses them.
- `align`: `left`, `center` or `right`, within the box `x` to `x + w`.
- `overflow`: what happens to text wider than `w`: `scroll` (the default) or `clip`.
- Scrolling: `mode` is `bounce` (to the end and back, the default), `jump` (to the end, then snap back) or `loop` (round
  and round, `gap` pixels apart; a `marquee`'s default); `speed_px_s` (10 if not given), `pause_ms` and `pause_end_ms`
  (rest at each end), `passes` (stop at the start after this many times; 0 = never).

### Any node

| property | notes |
|---|---|
| `blink_on_ms`, `blink_off_ms` | blinks |
| `show_ms: [from, to]` | visible only while the loop clock is in [from, to) ms: slides that take turns, such as the frames of a rain radar, in one scene |
| `show_period_ms` | with `show_ms`: the window comes round again this often |
| `vx_px_s`, `vy_px_s` | the node drifts this fast from where it was put (an aircraft between updates) |
| `xf`, `yf` | the fraction of a pixel of its position, so slow drift starts from the right place |

### Motion

The panel drives its top and bottom halves separately, so something moving fast across row 32 tears there. Speeds are
capped at about 10 px/s, or 30 px/s for a node wholly inside one half.

### Globe

The scene's `globe` object holds what is shown: `flown` and `ahead` (paths, `[[lat, lon], ...]`, up to 240 points each),
`ahead_dotted`, `marks` (up to 4) with `mark_labels`, `plane` (`[lat, lon]`) with `plane_label`, `from` and `to` (the view
centres at the start and end of the turn). Paths are drawn as given, so split long legs into points that follow the curve.

Up to 12 `globe` nodes can draw it, each in its own style:

- view: `from`, `to`, `hold_ms` (rest at each end of its `show_ms` window), `w_end` (radius at both ends, easing to `w`
  half way), `align` (`north`, `route`: the route straight across, `spin`: turning `spin_deg` about the Earth's axis,
  `heading`: the way to `to` upwards), `clip` (`[x0, y0, x1, y1]`);
- colours: `ocean`, `land`, `coast`, `rim` (or `false`), `grid_color`, `flown_color`, `ahead_color`, `mark_color`,
  `plane_color`;
- extras: `grid_deg`, `coast_every` (2 = dotted), `limb` (fade towards the edge), `aa` (smoother lines), `draw_on` (the
  flown path grows with the turn), `plane_blink_on_ms`, `plane_blink_off_ms`.

## Images

An `image` node names an asset (`"asset": "logo/BAW"`) and its content `hash`. The panel fetches `/asset/<id>` once and
keeps it until the hash changes. The format is `LWI1`, then width and height (16 bits each, little-endian), then RGB565
pixels row by row; exact black is transparent. `server/lwi.py` writes them.

## Between the panel and the server

On your local network, after pairing (`docs/SETUP.md`):

- `GET /stream`: the panel holds this open (Server-Sent Events). The server sends the current scene at once, then a new
  one whenever the picture changes. Scenes reach the panel no other way, so there are no version numbers.
- `GET /asset/<id>`: a picture for an `image` node.
- `GET /telemetry`: the panel's health report every few seconds. The reply tells it when new firmware is ready, which it
  fetches from `/firmware.bin` and installs only if the signature is right.

To see any app's scene: `curl -s "localhost:8099/scene.json?app=weather"`. To draw one as the panel would:
`sim/out/sim scene.json out.png 0` (the last number is the frame, 30 a second).
