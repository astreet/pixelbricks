# Wiring and bench power-up (staged)

## Power chain
```
65 W PD charger
   |  USB-C (right-angle cable)
PD trigger board (set/fixed 20 V)
   | 20 V +  ----[ 3 A ATC fuse ]--> Wago C --> rocker switch --> Wago D --> buck IN+ (red)
   | GND -  -------------------------------------------------------------> buck IN-/common GND
buck (potted, 12/24 V -> 5 V 10 A)
   | 5 V OUT+ (yellow) --> Wago A (5 V)  --+--> panel power lead red(s)
   |                                        +--> board 5V post   (no diode: see "Board's 5V wire" below)
   | GND (black, common) --> Wago B (GND) --+--> panel power lead black(s)
                                            +--> board GND post
Board <-- 16-pin ribbon --> panel HUB75 input (data only, no power)
```
The Wagos (A-D as built, confirmed 2026-12-04; E with the diode):

| Wago | Side | Wires in |
|---|---|---|
| A (3-port) | 5 V | buck yellow (5 V out), panel power lead red, wire to the board's 5V post |
| B (3-port) | GND | buck black (GND out), panel power lead black, wire to the board's GND post |
| C (2-port) | 20 V, always live | from the fuse, the switch's red wire |
| D | 20 V, switched | the switch's black wire, buck red (IN+) |

C and D carry 20 V: never put a board or panel wire in them.

Board's 5V wire: straight into Wago A. The board's USB port and its 5V posts feed the same rail, so USB from a computer
would feed the panel and the buck through the posts: pull the board's wire out of Wago A before plugging in USB.
Updates go over Wi-Fi (docs/SETUP.md), so USB is only for recovery.
Tried and dropped (2026-12-17): a Schottky diode (anode in Wago A, cathode with the board's wire in a 2-port Wago) kept
USB and the posts apart and measured as expected (board post 4.8 V, panel lead 0 V on USB alone), but the board then
did not start at power-on: the buck's slow soft-start ramp through the diode hangs the ESP32-S3 (RST, or plugging the
wire in with the buck already up, starts it fine; unplugging the ribbon made no difference). A 5 V power-on delay relay
module (screw terminals, ~1-2 s) between Wago A and the diode should fix it: the board then gets a clean, fast edge.
Untested.

Wires: 20 V side 20-22 AWG is fine (<2.5 A). 5 V side: 16 AWG / 1.5 mm2 or thicker, short runs (the panel can peak ~8 A at full white; our brightness cap keeps it far lower). Wago 221: strip 11 mm, lever up, push wire fully in, lever down, tug-test.

## Rules for every stage
- Power OFF (charger unplugged from the wall/trigger) before changing any wire. Re-measure after each change.
- Meter on DC volts. Red probe to +, black to GND. Never measure volts with leads in the 10 A/mA jacks.
- No loose bare ends: every unused or exposed conductor gets insulated.
- Red = +, black = GND everywhere. Check each connection twice against the part's silkscreen.
- USB from the Mac is never connected while the 5 V chain is powered (backfeed unverified).

## Stage 0: inspect (nothing connected)
- [ ] Read each part's listing/silkscreen: PD trigger voltage selection, buck input range (must include 20 V, with margin) and wire colours, fuse holder polarity not needed (fuse has none).
- [ ] Use the DIP-switch trigger board (screw terminal), switches 1-0-1 for 20 V. The PDC004 has no screw terminals.
- [ ] Charger label says 20 V / 3.25 A (65 W).

## Stage 1: charger + trigger only
- [ ] USB-C cable: charger -> trigger. Nothing on the trigger output.
- [ ] Measure trigger output: 20 V (19.5-20.5). Any other value: stop, unplug, recheck the setting.
- [ ] Unplug.

## Stage 2: add fuse and buck (no load on the buck output)
- [ ] Trigger + -> fuse -> buck IN+ (red). Trigger GND -> buck IN-/common (black). Fuse installed.
- [ ] Buck output leads (yellow, black) bare ends separated and insulated.
- [ ] Power on; measure buck output: 5.0-5.2 V, at its leads. Unplug.
- [ ] Check no 5 V ever exceeds ~5.3 V. If it does, stop: do not connect the board or panel.

## Stage 3: Wago split (still no load)
- [ ] Buck 5 V (yellow) into Wago A with two spare wires out (for panel, board). Buck GND into Wago B with two spare wires out.
- [ ] Power OFF; ohms between A and B: not ~0 (a few hundred ohm+ or open is fine). Do this BEFORE powering up.
- [ ] Power on; measure A to B: ~4.9 V (5.0-5.2 expected, 4.9 measured on this buck). Unplug.

## Stage 4: panel only (no ribbon, no board)
- [ ] Power OFF; ohms between the panel's red and black wires (at the Wago): not ~0.
- [ ] Panel power lead: all reds to Wago A, all blacks to Wago B. Mounting holes/metal not touching the leads.
- [ ] Power on; check 5 V at the panel lead end holds (>=4.9 V). Panel may show nothing or noise: that is fine. Smell/heat check after 30 s. Unplug.

## Stage 5: board powered by the chain (no USB, no ribbon yet)
- [ ] Board posts: confirm marking, then Wago A -> 5V post, Wago B -> GND post.
- [ ] Power on; the board's power LED lights. Measure 3.3 V is not required. Unplug.

Then continue with `checklist-first-flash.md` (it begins with flashing the board alone over USB, chain unplugged).

## Measured parts notes (2026-10-25)
- Buck: J2D50K2405, IN 12/24 V (label says 8-36 V), OUT 5 V 10 A (50 W). Wires red, yellow, 2x black. Which black is which: check continuity.
- Fuse: purple ATC = 3 A, in an inline holder; the wire came as a loop, cut it opposite the holder.
- Panel power harness: red and black wires end in fork (spade) lugs. Cut the forks off to use the Wago.
- PD trigger (AliExpress 1005012865529546, DIP board with screw terminal, no switch table in the listing):
  measured with an Apple ~85 W USB-C charger, switches 1 2 3 (1 = slider toward the ON label, to be confirmed):
  000=5 V, 001=5, 010=5, 011=5, 100=9, **101=20**, 110=9, 111=9. Use 101. Unexpected pattern, perhaps because the
  charger lacks some PDOs. Re-measure with other chargers before assuming this table.
