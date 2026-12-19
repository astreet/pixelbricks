# Waveshare ESP32-S3-RGB-Matrix: HUB75 pin map

Source: https://docs.waveshare.com/ESP32-Peripheral-Tutorials/Display/LED-Matrix (section 4.2, 4.3),
checked 2026-10-24. Fixed on the board, no wiring needed.

| Signal | GPIO | Signal | GPIO |
|---|---|---|---|
| R1 | 4  | R2 | 7  |
| G1 | 5  | G2 | 15 |
| B1 | 6  | B2 | 16 |
| A  | 18 | B  | 8  |
| C  | 3  | D  | 42 |
| E  | 9  | CLK| 41 |
| LAT| 40 | OE | 2  |

Library struct order: `{R1,G1,B1,R2,G2,B2,A,B,C,D,E,LAT,OE,CLK}` = `{4,5,6,7,15,16,18,8,3,42,9,40,2,41}`.
None clash with octal flash/PSRAM (GPIO 26-37).

Waveshare's own example (64x64 panel) uses `driver = SHIFTREG`, `clkphase = false`, brightness 90.
Our ICND2038S panel: library lists `ICN2038S` in `shift_driver` (alongside SHIFTREG, FM6124, FM6126A,
MBI5124, DP3246). Try ICN2038S first, then SHIFTREG, with clkphase both ways, during test patterns.
S3 notes: DMA buffer may go in PSRAM only with octal PSRAM (ours is); output clock capped ~13 MHz.

## Power: UNVERIFIED backfeed
Schematic (hardware/schematics PDF in waveshareteam/ESP32-S3-RGB-Matrix): the USB-C VBUS reaches the
`USB_5V` rail through a MOSFET + 2 PNP stage; a second Type-C footprint and the 5V screen posts also
feed `USB_5V`. I cannot confirm from the drawing that this blocks reverse current to USB.
**Rule: never have USB (computer) and the 5V posts powered at the same time.**
Flash with the buck/PD chain unplugged, panel disconnected from power; or power the whole thing from
the 5V chain only and unplug USB. Revisit once measured with a multimeter (continuity/voltage on the
5V posts with USB only).

## BOOT button
GPIO0, the board's BOOT button (Waveshare's own examples use it as a user button, `BOARD_BUTTON_PIN 0`). It is a
strapping pin: held at reset it starts the USB bootloader. The app firmware only reads it, with the pull-up, for
re-pairing (`firmware/src/net.cpp`: hold 5 s to forget the server, 10 s to forget the Wi-Fi too).

## Mics
Two MEMS mics + ES7210 ADC + ES8311 codec on board. Firmware must never init I2S audio, the codecs
or the mic pins.

## Observed on the physical parts (photos, 2026-10-25)
- Waveshare board has TWO USB-C ports: one labelled `USB` (data/programming) and one labelled `POWER` (5 V input;
  schematic H4 feeds `USB_5V`). Flash through `USB`. Having both inputs is by design, but the schematic still does not
  prove the USB port blocks reverse current, so the rule above stands until measured.
- Panel has `INPUT` and `OUTPUT` HUB75E 2x8 shrouded headers (keyed notch). Data MUST go to INPUT; OUTPUT is the
  daisy-chain output (arrow on the panel shows direction) and shows nothing if driven. Pinout printed on the panel:
  R1 G1 / B1 GND / R2 G2 / B2 E / A B / C D / CLK LAT / OE GND (standard HUB75E).
- Panel label: `ICND2038S+ICN2012`. If ICN2038S gives nothing or garbage in the test patterns, try SHIFTREG too.
- Power posts (photo, board held with USB-C ports on the left and text upright): `5V` is the bottom-left gold M3 post,
  `GND` is the bottom-right one. Their rings are also exposed on the back, so check clearance to the panel when mated.
