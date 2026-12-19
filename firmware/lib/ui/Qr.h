// QR codes: the setup screen's "join this Wi-Fi" code, and (through the simulator) the setup page's link for the phone.
// The encoder is Nayuki's qrcodegen (lib/qrcodegen, MIT).
#pragma once
#include <Adafruit_GFX.h>
#include "qrcodegen.h"

namespace ui {

class Qr {
public:
  static constexpr int MAX_VERSION = 10;   // 57 x 57 modules, up to 271 bytes at the lowest error correction
  // Encodes text at the smallest version that fits (with the strongest error correction that still fits).
  bool encode(const char *text);
  int size() const { return ok_ ? qrcodegen_getSize(qr_) : 0; }   // modules per side
  bool dark(int x, int y) const { return ok_ && qrcodegen_getModule(qr_, x, y); }
  // Draws it with a light border of `quiet` modules, scale x scale pixels per module. Returns the side in pixels.
  int draw(Adafruit_GFX &g, int x, int y, int scale, uint16_t dark, uint16_t light, int quiet = 2) const;

private:
  uint8_t qr_[qrcodegen_BUFFER_LEN_FOR_VERSION(MAX_VERSION)];
  uint8_t tmp_[qrcodegen_BUFFER_LEN_FOR_VERSION(MAX_VERSION)];
  bool ok_ = false;
};

} // namespace ui
