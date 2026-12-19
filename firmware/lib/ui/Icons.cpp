#include "Icons.h"

namespace ui {
namespace {
// Wi-Fi arcs and dot, MSB = left pixel.
const uint8_t WIFI_8X8[8] = {0x3C, 0x42, 0x99, 0x24, 0x18, 0x00, 0x18, 0x00};
constexpr uint16_t GREY = ((120 & 0xF8) << 8) | ((120 & 0xFC) << 3) | (120 >> 3);
constexpr uint16_t RED = 0xF800;
} // namespace

void drawOfflineIcon(Adafruit_GFX &g, int x, int y) {
  g.drawBitmap(x, y, WIFI_8X8, 8, 8, GREY);
  g.drawLine(x, y + 7, x + 7, y, RED);
}
} // namespace ui
