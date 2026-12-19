#include "panel.h"
#include <Preferences.h>
#include <hub75.h>

const char *const DRIVER_NAMES[DRIVER_COUNT] = {"GENERIC", "FM6126A/ICN2038S", "FM6124", "DP3246"};
static const Hub75ShiftDriver DRIVERS[DRIVER_COUNT] = {Hub75ShiftDriver::GENERIC, Hub75ShiftDriver::FM6126A,
                                                        Hub75ShiftDriver::FM6124, Hub75ShiftDriver::DP3246};

static bool validClock(int mhz) {
  return mhz == 8 || mhz == 10 || mhz == 16 || mhz == 18 || mhz == 20 || mhz == 23 || mhz == 27 || mhz == 32;
}

PanelSettings loadSettings() {
  Preferences p;
  PanelSettings s;
  p.begin("panel2", true);
  s.driver = p.getUChar("driver", s.driver);
  s.clkphase = p.getBool("clkphase", s.clkphase);
  s.brightness = p.getUChar("bright", s.brightness);
  s.latchBlanking = p.getUChar("latblk", s.latchBlanking);
  s.clockMHz = p.getUChar("clkmhz", s.clockMHz);
  s.minRefreshHz = p.getUShort("minhz", s.minRefreshHz);
  p.end();
  if (s.driver >= DRIVER_COUNT) s.driver = 0;
  if (s.brightness > MAX_BRIGHTNESS) s.brightness = MAX_BRIGHTNESS;
  s.latchBlanking = constrain(s.latchBlanking, 1, 8);
  if (!validClock(s.clockMHz)) s.clockMHz = 20;
  s.minRefreshHz = constrain(s.minRefreshHz, 30, 400);
  return s;
}

void saveSettings(const PanelSettings &s) {
  Preferences p;
  p.begin("panel2", false);
  p.putUChar("driver", s.driver);
  p.putBool("clkphase", s.clkphase);
  p.putUChar("bright", s.brightness);
  p.putUChar("latblk", s.latchBlanking);
  p.putUChar("clkmhz", s.clockMHz);
  p.putUShort("minhz", s.minRefreshHz);
  p.end();
}

bool Panel::begin(const PanelSettings &s) {
  Hub75Config cfg;
  cfg.panel_width = PANEL_W;
  cfg.panel_height = PANEL_H;
  cfg.scan_wiring = Hub75ScanWiring::STANDARD_TWO_SCAN;
  cfg.shift_driver = DRIVERS[s.driver];
  // Waveshare ESP32-S3-RGB-Matrix, see hardware/pins.md
  cfg.pins.r1 = 4;  cfg.pins.g1 = 5;  cfg.pins.b1 = 6;
  cfg.pins.r2 = 7;  cfg.pins.g2 = 15; cfg.pins.b2 = 16;
  cfg.pins.a = 18;  cfg.pins.b = 8;   cfg.pins.c = 3;  cfg.pins.d = 42; cfg.pins.e = 9;
  cfg.pins.lat = 40; cfg.pins.oe = 2; cfg.pins.clk = 41;
  cfg.output_clock_speed = static_cast<Hub75ClockSpeed>(s.clockMHz * 1000000u);
  cfg.latch_blanking = s.latchBlanking;
  cfg.min_refresh_rate = s.minRefreshHz;
  settleMs_ = 2000 / s.minRefreshHz + 2;
  cfg.clk_phase_inverted = s.clkphase;
  cfg.double_buffer = true;
  cfg.brightness = constrain(s.brightness, 0, MAX_BRIGHTNESS);
  drv_ = new Hub75Driver(cfg);
  if (!drv_->begin()) {
    delete drv_;
    drv_ = nullptr;
    return false;
  }
  fillScreen(0);
  show();
  return true;
}

void Panel::beginFrame() {
  while (millis() - lastFlipMs_ < settleMs_) delay(1);
}

void Panel::show() {
  if (!drv_) return;
  // GFXcanvas16 holds native little-endian RGB565.
  drv_->draw_pixels(0, 0, PANEL_W, PANEL_H, reinterpret_cast<const uint8_t *>(getBuffer()), Hub75PixelFormat::RGB565,
                    Hub75ColorOrder::RGB, false);
  drv_->flip_buffer();
  lastFlipMs_ = millis();
}

void Panel::setBrightnessCapped(int b) {
  if (drv_) drv_->set_brightness(constrain(b, 0, MAX_BRIGHTNESS));
}
