# Display design rules (128x64 panel)

Learned while iterating on the flight screen; they apply to every screen.

1. **Grid.** Everything aligns to whole pixels on a grid: 2 px margin round the content, 2 px between elements (rows, logo to
   text), no stray 1 px or 3 px gaps. Check by measuring rows in a render, not by eye.
2. **Edges line up.** The top of the logo lines up with the top of the text beside it, and the bottom with the bottom of the
   text. Measure glyph rows, not text boxes: capitals and digits in the 5x7 font are 7 rows (baseline on the last row).
   Row budget beside a 30 px logo: callsign 7 + 1 + route capitals 13 + 2 + type line 7 = 30.
3. **Consistent gaps.** The gap right of the logo equals the margin on its top and left (2 px); the gap under it equals the
   gap between rows (2 px).
4. Right-aligned text ends 2 px from the right edge (boxes end at x=127, as the font adds a trailing blank column).
5. Dark colours vanish on LEDs: lift brightness, keep hue. Logos are 30x30, cropped to content (see `server/scripts/logo_convert.py`).

6. **Align by ink, not by box.** Left-aligned text is shifted by the glyph's left bearing (`server/fonts.json` `lb`, from
   `sim/fontdump.sh`) so the first lit pixel of every row sits on the same column. In the big font 'B' starts 1 px in and 'T' 2 px in.
7. **Equal row gaps.** With a 31 px logo the text block is callsign 7 + 2 + route capitals 13 + 2 + type line 7 = 31 rows, so both
   gaps are 2 px and the block spans the logo's rows exactly.
