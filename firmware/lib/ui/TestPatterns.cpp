#include "TestPatterns.h"
#include "Icons.h"

namespace ui {
namespace {
constexpr uint16_t rgb(uint8_t r, uint8_t g, uint8_t b) {
  return ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3);
}
constexpr uint16_t WHITE = 0xFFFF, RED = rgb(255, 0, 0), GREEN = rgb(0, 255, 0), BLUE = rgb(0, 0, 255);
constexpr uint16_t CYAN = rgb(0, 255, 255), DIMW = rgb(90, 90, 90);
const char *const NAMES[] = {"colour bars", "geometry", "row bands", "gradients", "scan lines", "text", "alignment", "black", "slow line", "line left", "offline icon"};
constexpr int COUNT = sizeof(NAMES) / sizeof(NAMES[0]);

void label(Adafruit_GFX &g, int x, int y, const char *s, uint16_t c, uint8_t size = 1) {
  g.setTextSize(size);
  g.setTextColor(c);
  g.setCursor(x, y);
  g.print(s);
}

// Thirds of red/green/blue: confirms colour order and that every column lights.
void colourBars(Adafruit_GFX &g) {
  const int w = g.width(), h = g.height();
  const int x1 = w / 3, x2 = 2 * w / 3; // integer split points; each band runs to the next one's start, no gap
  g.fillRect(0, 0, x1, h, RED);
  g.fillRect(x1, 0, x2 - x1, h, GREEN);
  g.fillRect(x2, 0, w - x2, h, BLUE);
  label(g, 17, 24, "R", WHITE, 2);
  label(g, 59, 24, "G", WHITE, 2);
  label(g, 101, 24, "B", WHITE, 2);
}

// Edges, corners and diagonals: confirms 128x64 geometry, no shifted/mirrored/swapped halves.
void geometry(Adafruit_GFX &g) {
  const int w = g.width(), h = g.height();
  g.drawRect(0, 0, w, h, WHITE);
  g.drawLine(0, 0, w - 1, h - 1, DIMW);
  g.drawLine(w - 1, 0, 0, h - 1, DIMW);
  g.drawFastHLine(0, h / 2, w, CYAN);       // boundary between the two scan halves
  for (int x = 0; x < w; x += 16) g.drawFastVLine(x, 0, 4, WHITE);
  label(g, 3, 3, "TL", RED);
  label(g, w - 15, 3, "TR", GREEN);
  label(g, 3, h - 11, "BL", BLUE);
  label(g, w - 15, h - 11, "BR", WHITE);
  label(g, 46, 20, "128x64", WHITE);
  label(g, 34, 40, "top/bottom", CYAN);
}

// Eight 8-row bands with their first row number: wrong row order or swapped halves is obvious.
void rowBands(Adafruit_GFX &g) {
  const uint16_t cols[8] = {RED, rgb(255, 128, 0), rgb(255, 255, 0), GREEN, CYAN, BLUE, rgb(160, 0, 255), WHITE};
  for (int b = 0; b < 8; b++) {
    g.fillRect(0, b * 8, g.width(), 8, cols[b]);
    char buf[8];
    snprintf(buf, sizeof buf, "%d", b * 8);
    const uint16_t ink = (b == 5 || b == 6) ? WHITE : 0; // black is unreadable on the dark bands
    label(g, 4, b * 8, buf, ink);
    label(g, g.width() - 24, b * 8, buf, ink);
  }
}

// Ramps: each channel from 0 to full across the width. Shows colour depth and banding.
void gradients(Adafruit_GFX &g) {
  const int w = g.width();
  for (int x = 0; x < w; x++) {
    uint8_t v = x * 255 / (w - 1);
    g.drawFastVLine(x, 0, 16, rgb(v, v, v));
    g.drawFastVLine(x, 16, 16, rgb(v, 0, 0));
    g.drawFastVLine(x, 32, 16, rgb(0, v, 0));
    g.drawFastVLine(x, 48, 16, rgb(0, 0, v));
  }
}

// A moving column and row: ghosting, dropped columns and row mapping show up as the lines move.
void scanLines(Adafruit_GFX &g, uint32_t frame) {
  const int w = g.width(), h = g.height();
  g.drawRect(0, 0, w, h, DIMW);
  g.drawFastVLine(frame % w, 0, h, WHITE);      // 1 px per frame = 30 px/s
  g.drawFastHLine(0, (frame / 2) % h, w, CYAN); // 15 px/s
}

void textSizes(Adafruit_GFX &g) {
  label(g, 0, 0, "Pixelbricks 19:52", rgb(255, 150, 0));
  label(g, 0, 12, "0123456789", WHITE, 2);
  label(g, 0, 32, "AaBbCc", GREEN, 3);
  label(g, 0, 56, "size 1 text, 21 chars!", DIMW);
}

// Full-height vertical lines every 8 px, plus a marker at the 32-row boundary. Any horizontal offset between the
// top and bottom halves shows as a kink at the middle; a half that is one pixel off shows by how far it moves.
void alignment(Adafruit_GFX &g) {
  const int w = g.width(), h = g.height();
  for (int x = 0; x < w; x += 8) g.drawFastVLine(x, 0, h, x % 32 == 0 ? WHITE : DIMW);
  g.drawFastVLine(w - 1, 0, h, WHITE);
  g.drawFastHLine(0, h / 2 - 1, 4, CYAN);
  g.drawFastHLine(0, h / 2, 4, CYAN);
}
} // namespace

int testPatternCount() { return COUNT; }
const char *testPatternName(int index) { return NAMES[index % COUNT]; }

void drawTestPattern(Adafruit_GFX &g, int index, uint32_t frame) {
  g.fillScreen(0);
  g.setTextWrap(false);
  switch (index % COUNT) {
  case 0: colourBars(g); break;
  case 1: geometry(g); break;
  case 2: rowBands(g); break;
  case 3: gradients(g); break;
  case 4: scanLines(g, frame); break;
  case 5: textSizes(g); break;
  case 6: alignment(g); break;
  case 7: break; // blank: nothing drawn
  case 10: label(g, 4, 4, "offline icon:", WHITE); drawOfflineIcon(g, 90, 4); drawOfflineIcon(g, 60, 30); break;
  case 9: g.drawFastVLine(g.width() - 1 - frame % g.width(), 0, g.height(), WHITE); break; // 30 px/s leftwards
  case 8: g.drawFastVLine((frame / 15) % g.width(), 0, g.height(), WHITE); break; // steps 1 px per 0.5 s
  }
}
} // namespace ui
