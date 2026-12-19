#!/usr/bin/env python3
"""Generate the PWA icons (192, 512, maskable 512): a dot-matrix display with an arrow lit up, like the route arrow on the
panel. Drawn at 8x and reduced with LANCZOS (PIL's primitives are not anti-aliased). Run: uv run --with pillow python
server/scripts/gen_icons.py"""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "web" / "icons"
BG, OFF, ON = (14, 14, 14), (48, 32, 12), (255, 150, 0)
SS = 8
# 13 x 7 dot grid; # = lit. A route arrow with a single-pixel tip, like the one on the panel.
GRID = [
    ".............",
    "......#......",
    ".......#.....",
    "..#########..",
    ".......#.....",
    "......#......",
    ".............",
]


def render(px, glyph_scale, background):
    big = px * SS
    img = Image.new("RGB" if background else "RGBA", (big, big), BG if background else (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cols, rows = len(GRID[0]), len(GRID)
    cell = big * glyph_scale / cols
    ox, oy = (big - cell * cols) / 2, (big - cell * rows) / 2
    for r, line in enumerate(GRID):
        for c, ch in enumerate(line):
            cx, cy = ox + (c + 0.5) * cell, oy + (r + 0.5) * cell
            rad = cell * 0.36
            d.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=ON if ch == "#" else OFF)
    return img.resize((px, px), Image.LANCZOS)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    render(192, 0.86, True).save(OUT / "icon-192.png")
    render(512, 0.86, True).save(OUT / "icon-512.png")
    render(512, 0.62, True).save(OUT / "icon-maskable-512.png")  # glyph kept inside the maskable safe zone
    print("wrote", sorted(p.name for p in OUT.iterdir()))


if __name__ == "__main__":
    main()
