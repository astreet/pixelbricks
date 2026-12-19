# Checklist: first flash and panel test (firmware `test` env)

Do `wiring-and-bench-power.md` first (20 V and 5 V verified, polarity checked).

## A. Flash the board alone (no panel, no ribbon, no 5 V chain)
- [ ] 5 V chain (PD trigger, buck, Wago) UNPLUGGED. Backfeed protection is unverified: USB and the 5 V posts are never both live.
- [ ] Nothing connected to the board's 5V/GND posts, no ribbon cable.
- [ ] USB-C from the Mac into the board. If it does not enumerate, hold BOOT, tap RST, release BOOT.
- [ ] `cd firmware && pio run -e test -t upload`, then `pio device monitor`. Expect "HUB75 test: 128x64, driver ICN2038S...".
- [ ] Unplug USB.

## B. Connect the panel (everything unpowered)
- [ ] Ribbon: red stripe = pin 1 at BOTH ends; board socket pin 1 marking matches. Fully seated, not offset by a row.
- [ ] Panel power lead: red = 5 V, black = GND. Wago: all reds together, all blacks together.
- [ ] Board 5V/GND posts: right polarity (check marking, then continuity to the Wago).
- [ ] Multimeter: no short between 5 V and GND at the Wago (resistance not ~0 ohm).

## C. Power up (USB still UNPLUGGED)
- [ ] Plug in the PD charger. Panel shows patterns at brightness 32 of max 64.
- [ ] If it is wrong, unplug the charger first. To change settings, unplug the 5 V chain, then connect USB.

## Using the test app (serial console, Enter after each command)
`i` info, `n`/`p` pattern, `h` hold, `b 40` brightness (capped at 64), `d` next driver, `c` toggle clock phase.
`d` and `c` save to flash and reboot. Order to try: ICN2038S/clkphase 0, ICN2038S/1, SHIFTREG/0, SHIFTREG/1.
Pass = clean colour bars (R,G,B in order), correct corners, no shifted halves, steady gradients, no ghost lines.
Note which combination works in `docs/PLAN.md`, then set it as the default in `src/panel.h`.
If serial is not reachable while the 5 V chain is on (USB must stay out), use `pio run -e test -t upload` only with the chain off, then re-power from the chain.
