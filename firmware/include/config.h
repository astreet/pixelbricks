// Panel and safety constants. Pin map: hardware/pins.md (Waveshare ESP32-S3-RGB-Matrix).
#pragma once

constexpr int PANEL_W = 128;
constexpr int PANEL_H = 64;

// Hard brightness cap (0-255). Prefer dark backgrounds. 64 is about 25%.
constexpr int MAX_BRIGHTNESS = 64;
constexpr int DEFAULT_BRIGHTNESS = 32;

// Never enable or read the onboard microphones / ES7210 / ES8311 audio codec.
