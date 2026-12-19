// Panel test patterns, pure Adafruit_GFX so they also render in the simulator.
#pragma once
#include <Adafruit_GFX.h>

namespace ui {
int testPatternCount();
const char *testPatternName(int index);
// frame counts rendered frames at 30 fps and drives the animated patterns, so motion is the same every frame.
void drawTestPattern(Adafruit_GFX &g, int index, uint32_t frame);
} // namespace ui
