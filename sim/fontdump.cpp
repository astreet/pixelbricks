// Prints font metrics as JSON for the Mac-side layout code: sim/fontdump.sh > server/fonts.json
#include <Adafruit_GFX.h>
#include <cstdio>
#include "Scene.h"

int main() {
  printf("{\n");
  for (int i = 0; i < scene::fontCount(); i++) {
    const scene::FontInfo &f = scene::fontAt(i);
    // Cap height: top of 'H' above the baseline (built-in 5x7 font: 7 rows, drawn from the top of an 8 px line).
    int cap = 7, capTop = 0; // built-in font: capitals start at the top of the 8 px line box
    if (f.gfx) {
      const GFXglyph &h = f.gfx->glyph['H' - f.gfx->first];
      cap = h.height;
      capTop = f.ascent + h.yOffset; // distance from the top of the line box to the top of a capital
    }
    printf("  \"%s\": {\"ascent\": %d, \"line\": %d, \"cap\": %d, \"cap_top\": %d, \"adv\": [", f.name, f.ascent,
           f.lineHeight, cap, capTop);
    for (int c = 32; c < 127; c++) {
      char s[2] = {(char)c, 0};
      printf("%d%s", scene::textWidth(f, s), c < 126 ? ", " : "");
    }
    printf("], \"lb\": [");
    for (int c = 32; c < 127; c++) printf("%d%s", scene::leftBearing(f, (uint8_t)c), c < 126 ? ", " : "");
    printf("]}%s\n", i + 1 < scene::fontCount() ? "," : "");
  }
  printf("}\n");
}
