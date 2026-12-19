// Small status icons drawn by the device itself (not by the Mac), so they still appear when the Mac is unreachable.
#pragma once
#include <Adafruit_GFX.h>

namespace ui {
// 8x8 Wi-Fi/offline marker: wifi arcs with a red slash.
void drawOfflineIcon(Adafruit_GFX &g, int x, int y);
}
