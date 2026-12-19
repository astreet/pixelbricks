#pragma once
#include <Adafruit_GFX.h>
#include "config.h"

// Panel driver settings, persisted in NVS so the serial console can try variants without reflashing.
struct PanelSettings {
  uint8_t driver = 0;        // index into DRIVER_NAMES
  bool clkphase = false;     // inverted clock phase (MBI5124 only, per the library)
  uint8_t brightness = DEFAULT_BRIGHTNESS;
  uint8_t latchBlanking = 1; // OE blanking cycles during LAT; library default 1
  uint16_t minRefreshHz = 120; // about 144 Hz real, ~36 brightness steps per channel. Higher refresh trades colour depth for
                               // less seam shear on fast motion; see the table in docs/PLAN.md
  uint8_t clockMHz = 20;     // 8, 10, 16, 18, 20, 23, 27 or 32; library default 20
};

constexpr int DRIVER_COUNT = 4;
extern const char *const DRIVER_NAMES[DRIVER_COUNT];

PanelSettings loadSettings();
void saveSettings(const PanelSettings &s);

class Hub75Driver;

// Draw with Adafruit_GFX as usual (it is an RGB565 canvas), then call show() to push the frame to the panel.
class Panel : public GFXcanvas16 {
public:
  Panel() : GFXcanvas16(PANEL_W, PANEL_H) {}
  // Returns false if the DMA buffer could not be allocated.
  bool begin(const PanelSettings &s);
  // Call before drawing each frame. flip_buffer() returns at once and the panel only switches buffers at its next
  // frame boundary, so drawing sooner would overwrite the picture still on screen.
  void beginFrame();
  // Push the canvas to the panel and swap buffers.
  void show();
  // Applies the brightness cap. Always use this instead of the driver's own setter.
  void setBrightnessCapped(int b);

private:
  Hub75Driver *drv_ = nullptr;
  uint32_t lastFlipMs_ = 0;
  uint32_t settleMs_ = 34; // two refresh periods at the configured minimum refresh rate
};
