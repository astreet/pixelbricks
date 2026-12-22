# pixelbricks: notes for coding assistants

A 128 x 64 LED panel (ESP32-S3) that draws scenes sent by a server on a Mac. Apps are Python files on the Mac.
`README.md` has the overview, `docs/` the details.

## Helping someone set up their panel

They are often new to Terminal: say what each step does, and tell them exactly what to click.

- **Install:** `~/pixelbricks/install.sh` (clone `https://github.com/astreet/pixelbricks` into `~/pixelbricks` first).
  It needs Apple's command line tools: if `git` or the installer offers to install them, the person clicks
  **Install** in the window that opens and waits; then run it again. Running it again is always safe.
- **What it does:** creates `~/.config/pixelbricks/` (settings, an API token, a firmware signing key), builds the
  panel simulator, starts the server as a login item (launchd `local.pixelbricks.server`, port 8099), and opens the
  Setup page at `http://localhost:8099/#setup`.
- **Never print or paste** the contents of `~/.config/pixelbricks/` (the API token and signing key are secrets).
- **macOS may ask** whether Python can accept incoming network connections: the person should click **Allow**
  (the panel and their phone connect to it).
- **Is it running?** `curl -s localhost:8099/api/status` (the `device` part says whether the panel is connected).
  Logs: `~/pixelbricks/logs/server.err.log`. Restart: `launchctl kickstart -k gui/$(id -u)/local.pixelbricks.server`.

### What the panel's screen means

| Panel shows | Meaning | Next |
|---|---|---|
| **Join Wi-Fi** + QR code | no Wi-Fi yet | join its network with the phone, pick the home Wi-Fi on the page that opens |
| **Couldn't join** | wrong Wi-Fi password, or a 5 GHz-only network | try again from the phone |
| **No server** + QR code | on Wi-Fi, no server found | install, and check the server's computer is on the same Wi-Fi (not a guest network) |
| **Pair this panel** + 6 digits | found the server | the person types the code on the Setup page |
| **Paired** | done | set the Location on the Setup page |
| **Can't find server** | it was paired, the server is gone | is the server running? After 3 minutes it shows a code to pair with this server |

`docs/SETUP.md` has every step in detail, including starting again from scratch.

## Adding an app

Follow `docs/WRITING_APPS.md`. The person's apps go in their own folder (`~/my-panel`, an `"extra"` root in
`~/.config/pixelbricks/config.json`), not in this repo, so updates don't clash. An app is a file in its `apps/` with
`APPS = {"name": function}`, **and its name must be in that folder's `show.json`** or it stays hidden.

Check it yourself before saying it works:

```sh
curl -s localhost:8099/api/apps          # the name is in "apps", and "errors" is empty
curl -s "localhost:8099/scene.json?app=NAME" > /tmp/scene.json
~/pixelbricks/sim/out/sim /tmp/scene.json /tmp/scene.png 0     # exactly what the panel would draw: look at it
```

## Working on the code

- Apps: see **Adding an app** below; `docs/PLUGINS.md` for tabs and endpoints.
- Screen layout rules: `docs/DESIGN.md`. Every node type: `docs/SCENE_PROTOCOL.md`.
- Tests: `python3 tests/e2e.py --no-service` (a fresh install with a fake panel, in a temporary home folder).
- Firmware: PlatformIO (`uv tool install --python 3.13 platformio`); `server/scripts/publish_firmware.sh` builds,
  signs and sends it to the panel over Wi-Fi. Never flash over USB with the panel's 5 V supply connected.
