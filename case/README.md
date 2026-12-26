# Case

A 3D-printed back cover for a 128 x 64 P2.5 panel (320 x 160 mm), with room for the board and the power parts in
[`../hardware/wiring-and-bench-power.md`](../hardware/wiring-and-bench-power.md). It comes in two halves, sized for a
180 x 180 mm print bed.

It was designed around one particular set of parts. Your panel's screw holes, switch, fuse holder or power board may
differ, so **print the fit tests first**.

## What to print

The files are in `stl/`, already turned the right way up for printing.

| File | What it is |
|---|---|
| `cover_left.stl`, `cover_right.stl` | the two halves of the back cover |
| `seam_splice.stl` | glued inside across the join, to hold the halves level |
| `flash_plug.stl` | snap-in cover for the board's USB slot |
| `easel.stl` | shelf stand: print two |

Fit tests, much quicker than a whole half:

| File | What it checks |
|---|---|
| `fit_holes_left.stl`, `fit_holes_right.stl` | all 12 screw holes against your panel |
| `fit_end.stl` | the power switch, the USB-C power opening and two of the screw holes |
| `fit_wago.stl`, `fit_wago2.stl` | how tightly the 3-wire and 2-wire Wago connectors are held |
| `fit_fuse.stl` | five fuse-holder clips: keep the grip that clicks in without strain |

## Parts it expects

- Waveshare ESP32-S3-RGB-Matrix board, at the end with the USB slot.
- USB-C PD trigger board (PCB 28 x 11.3 mm), 20 mm round rocker switch, inline ATC blade fuse holder.
- 12/24 V to 5 V buck converter (46 x 32 x 18 mm, screw ears 53 mm apart).
- Wago 221 lever connectors: up to three 221-413 and three 221-412.
- M4 screws into the panel's inserts (M4 x 10), two M3 screws and nuts for the buck, a few cable ties.

It hangs on two screws through the keyholes in the back, or stands on a shelf on the two easels.

## Changing it

`case.py` makes every STL and the preview pictures; `Dimens.md` has the raw measurements. Values marked `CHECK` in the
script were read off photos, not measured. From this folder:

```sh
python3 -m venv .venv
.venv/bin/pip install manifold3d numpy pillow matplotlib
.venv/bin/python case.py
```
