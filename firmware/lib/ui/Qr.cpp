#include "Qr.h"
#include <string.h>

namespace ui {

bool Qr::encode(const char *text) {
  // encodeText picks the densest mode the text allows: all upper case, digits and " $%*+-./:" go in alphanumeric
  // mode; the lower-case setup address goes in byte mode, a 29 x 29 code: the largest that fits at 2 LEDs a module
  ok_ = strlen(text) < sizeof tmp_ &&
        qrcodegen_encodeText(text, tmp_, qr_, qrcodegen_Ecc_LOW, qrcodegen_VERSION_MIN, MAX_VERSION, qrcodegen_Mask_AUTO, true);
  return ok_;
}

int Qr::draw(Adafruit_GFX &g, int x, int y, int scale, uint16_t darkC, uint16_t lightC, int quiet) const {
  if (!ok_) return 0;
  const int n = size(), side = (n + 2 * quiet) * scale;
  g.fillRect(x, y, side, side, lightC);
  for (int my = 0; my < n; my++)
    for (int mx = 0; mx < n; mx++)
      if (dark(mx, my)) g.fillRect(x + (mx + quiet) * scale, y + (my + quiet) * scale, scale, scale, darkC);
  return side;
}

} // namespace ui
