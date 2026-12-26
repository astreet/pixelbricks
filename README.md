# pixelbricks

**Got a panel and want to set it up? Start with [new/](new/).**

Apps for a 128 x 64 LED panel, written in Python on your Mac and live on the panel a second after you save. The panel
never needs a reflash for a new app.

The panel (an ESP32-S3 driving a HUB75 LED matrix) is a renderer. The Mac sends it **scenes**: text, shapes, images,
scrolling marquees, countdowns, even a spinning globe. The panel draws them and runs the animation itself. A browser
copy of the same renderer (WebAssembly) shows the exact picture in the phone app, so you can build without the panel
in front of you.

Included apps:

| App | What it shows | Needs |
|---|---|---|
| `weather` | rain radar over a map of home, the time, temperature and warnings; a 2-hour rain chart | nothing (in the US, warnings and temperatures from the National Weather Service; in the UK, from the Met Office with free keys; elsewhere the temperature is the forecast's) |
| `planes` (flight radar) | a card for the plane you could look up and see (type, height, where to look, and its route), else a radar of the aircraft around over a map, centred between home and the airports nearby. Settings: which way your window looks, how far to look, an extra airport, moving or hiding the map | nothing (free ADS-B feeds, no antenna); **routes need a FlightAware AeroAPI key** |
| `flight` | one flight followed from gate to gate: where it is and when it lands, then a globe; its card while you can see it from home | a FlightAware AeroAPI key |
| `demo/*` | every widget the panel can draw (hidden: add `"demo"` to `server/show.json` to list them) | |

## Getting started

1. **Hardware:** a Waveshare ESP32-S3-RGB-Matrix board on a 128 x 64 P2.5 HUB75 panel, and a 5 V supply. See
   [hardware/](hardware/) for the wiring and power notes.
2. **The Mac:** a Mac that stays on (a Mac mini is ideal), on the same 2.4 GHz Wi-Fi as the panel.
   ```sh
   git clone https://github.com/astreet/pixelbricks
   cd pixelbricks
   ./install.sh
   ```
3. **The panel:** plug it in and follow its screen: join its Wi-Fi with your phone, then type the 6-digit code it shows
   on the Setup page. [docs/SETUP.md](docs/SETUP.md) has every step.

## Making your own

- [docs/WRITING_APPS.md](docs/WRITING_APPS.md): your first app, in five minutes.
- [docs/PLUGINS.md](docs/PLUGINS.md): apps, phone-app tabs and endpoints, and where your own code lives (outside this
  repo, so updates never clash with it).
- [docs/SCENE_PROTOCOL.md](docs/SCENE_PROTOCOL.md): every node type the panel draws.
- [docs/DESIGN.md](docs/DESIGN.md): layout rules that make a 128 x 64 screen look sharp.

## What's where

```
server/     the Mac side: HTTP server, scenes, apps, the phone app (server/web), pairing and firmware updates
firmware/   the panel (PlatformIO): renderer, Wi-Fi setup, pairing, signed updates over Wi-Fi
sim/        the same renderer for the Mac (PNG) and the browser (WebAssembly), and its tests
new/        what someone with a new panel reads first
modules/    optional add-ons that are always loaded (the UK Met Office weather source)
examples/   a starter app and phone-app tab to copy
tests/      end-to-end tests: a fake panel pairs, streams and updates against a fresh install
hardware/   wiring, power and first-flash notes
case/       a 3D-printed back cover and shelf stand: STL files and the script that makes them
```

## Licence

MIT (see [LICENSE](LICENSE)). Fonts, libraries and data from elsewhere, and their licences, are listed in
[NOTICE.md](NOTICE.md). Most of this code was written with Claude Code.
