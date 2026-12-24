# Setting up a panel

You need: the panel (a Waveshare ESP32-S3-RGB-Matrix board on a 128 x 64 HUB75 panel), a Mac that stays on (a Mac
mini is ideal), a 2.4 GHz Wi-Fi network, and a phone.

## 1. The Mac

In Terminal (⌘ Space, `Terminal`):

```sh
git clone https://github.com/astreet/pixelbricks ~/pixelbricks && ~/pixelbricks/install.sh
```

If a window offers to install the command line developer tools, click **Install**, wait, then run the line again.
Later, `~/pixelbricks/install.sh` on its own runs the installer again.

It checks for Apple's command line tools (and asks you to install them if they are missing), creates
`~/.config/pixelbricks/` with an API token and a firmware signing key, installs the server as a login item so it is always
running, and opens the **Setup** page in your browser.

If macOS asks whether Python may accept incoming network connections, choose **Allow**: the panel and your phone connect
to it. Running `install.sh` again is safe; it keeps your settings, token and key.

## 2. Firmware on a new board (once, over USB)

A board straight from the box needs the firmware once over USB. After that, updates go over Wi-Fi (step 6).

1. Install PlatformIO: `brew install uv && uv tool install --python 3.13 platformio`.
2. **Power the board from USB only.** Never connect the Mac's USB while the panel's 5 V supply is on: the board does
   not keep the two apart (`hardware/pins.md`): with the board wired in, pull its 5V wire out first
   (`hardware/wiring-and-bench-power.md`).
3. Connect the board's port labelled **USB** to the Mac and run `server/scripts/publish_firmware.sh --usb`.
   If the board is not found, hold **BOOT**, tap **RST**, release **BOOT**, and run it again.

## 3. Wi-Fi

When the panel has no Wi-Fi it knows (or cannot reach it for a minute), it opens its own network, **Pixelbricks-XXXX**,
and shows a QR code for it.

1. Scan the code with your phone's camera (or join Pixelbricks-XXXX in the phone's Wi-Fi settings).
2. A page opens (if it does not, go to http://192.168.4.1). Pick your home network from the menu and type its password
   (a hidden network: choose **Other** and type its name).
3. The panel shows **Joining**, then looks for the server. If the password was wrong it says so; try again.

Only 2.4 GHz networks work (the board has no 5 GHz radio), and not ones with a sign-in page (hotels, some guest
networks). Away from home, a phone's hotspot works: on an iPhone, turn on **Maximize Compatibility** so it uses 2.4 GHz,
and put the Mac on the same hotspot.

## 4. Pairing

On your Wi-Fi the panel looks for the server (**No server**, with a QR code to these steps). Once it finds it, it shows a
6-digit code. The Setup page lists the panel: type the code there.

Pairing is how the panel learns this server's firmware signing key. From then on it installs only firmware signed by this
server, and only talks to this server. Nobody else on the network can pair it without seeing the code on the panel.

## 5. Settings

On the Setup page:
- **Location**: a street address, a postcode, or a town or city. The weather map is centred here (its water and rivers are fetched once, about 10 MB), times use its time zone, and the units follow its country (°F, a 12-hour clock and miles in the US).
- **Units**: change them if you like.
- **Night**: optional hours when the panel is off.
- **US warnings**: in the US, weather warnings and temperatures come from the National Weather Service with no key.

- **Each app's settings** are under it on the Apps tab (the **Settings** button under the preview): the flight radar's
  view from your window, its radius, an extra airport for its map, a FlightAware key (needed by the flight tracker, and for the routes on the flight radar), and in the UK the weather app's free Met Office keys.
- **Your phone**: scan the code (on the same Wi-Fi) to open the app on your phone, allowed to change things. Add it to
  the home screen.

## 6. Firmware updates

`server/scripts/publish_firmware.sh` builds the firmware (PlatformIO, step 2), signs it with this server's key and offers
it to the panel, which installs it within a few seconds and restarts. `publish_firmware.sh --bin FILE` signs and offers
a firmware built elsewhere. A new build is on probation until it reaches this server: if it cannot
within 5 minutes, or keeps restarting, the panel goes back to the build it had and does not take that one again.

## Starting again

On the Setup page, the panel's **Restart**, **Forget this server** (it shows a new pairing code, for pairing with another
server) and **Forget server and Wi-Fi** (it opens its setup network) buttons. Before giving a panel away, use the last one.

**When its server is gone** (replaced, or the panel has moved house), there is nothing to do on the old one: once the panel
has not heard from its server for three minutes it shows **Can't find server** with a pairing code (after ten if it still
had a picture up), and any computer running
pixelbricks on the same Wi-Fi can take it over by typing that code on its Setup page. If the old server comes back first,
nothing changes.

Or hold the board's **BOOT** button (inside the case):
- **5 seconds**, then let go: the panel forgets its server and shows a new pairing code (for a new server, or a new key).
- **10 seconds**, then let go: it forgets the Wi-Fi too and opens its setup network.

The panel counts down while you hold it.

## If something is wrong

| The panel shows | What it means |
|---|---|
| Connecting... | starting up, or Wi-Fi not reached yet (after a minute it opens its setup network) |
| Join Wi-Fi | no Wi-Fi that works: see step 3 |
| No server | on Wi-Fi, but no server answers. Is its computer on, on the same Wi-Fi, and the server running (`./install.sh` again)? Guest networks often block devices finding each other. |
| Pair this panel | type the code on the Setup page |
| Can't find server | paired, but its server is not answering. Is it on? To use another server, type the code shown on that server's Setup page. |
| Set up needed | an app is missing a setting: the message says which |

The server's log is in `logs/server.err.log`; the Setup page and the Device tab show what the panel reports.
