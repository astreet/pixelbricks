// WebAssembly build of the panel's renderer: the same Scene.cpp / Assets.cpp / Adafruit_GFX that run on the ESP32, driven from
// JavaScript. The page feeds it scene JSON and image assets, calls render() each animation frame with a millisecond clock (the
// browser's performance.now() plays the part of the device's millis()), and paints the 128x64 RGB565 buffer to a canvas.
#include <Adafruit_GFX.h>
#include <ArduinoJson.h>
#include <emscripten.h>
#include <stdio.h>
#include <string.h>
#include "Scene.h"

constexpr int W = 128, H = 64;
static GFXcanvas16 canvas(W, H);
static scene::Scene sc;
static char lastErr[96] = "";
static char missingBuf[1024];

extern "C" {

// 1 if the scene was accepted. On failure ws_error() says why and the current scene stays.
EMSCRIPTEN_KEEPALIVE int ws_load(const char *json, uint32_t nowMs) {
  JsonDocument doc;
  if (deserializeJson(doc, json)) { snprintf(lastErr, sizeof lastErr, "bad json"); return 0; }
  const char *err = nullptr;
  if (!sc.load(doc.as<JsonObjectConst>(), nowMs, &err)) { snprintf(lastErr, sizeof lastErr, "%s", err ? err : "scene rejected"); return 0; }
  return 1;
}
EMSCRIPTEN_KEEPALIVE const char *ws_error() { return lastErr; }

// 1 if something was redrawn into the buffer (as on the panel, an unchanged picture is left alone).
EMSCRIPTEN_KEEPALIVE int ws_render(uint32_t nowMs) { return sc.render(canvas, nowMs) ? 1 : 0; }
EMSCRIPTEN_KEEPALIVE const uint16_t *ws_pixels() { return canvas.getBuffer(); }

EMSCRIPTEN_KEEPALIVE void ws_set_max_motion(float pxPerS) { sc.setMaxMotion(pxPerS); }
EMSCRIPTEN_KEEPALIVE void ws_invalidate() { sc.invalidate(); }

// Images the scene wants that are not cached yet, as lines "id<TAB>hash".
EMSCRIPTEN_KEEPALIVE const char *ws_missing() {
  char ids[8][scene::ASSET_ID_MAX + 1];
  uint32_t hashes[8];
  int n = sc.missingAssets(ids, hashes, 8), o = 0;
  missingBuf[0] = 0;
  for (int i = 0; i < n && o < (int)sizeof missingBuf - 64; i++) o += snprintf(missingBuf + o, sizeof missingBuf - o, "%s\t%u\n", ids[i], hashes[i]);
  return missingBuf;
}
EMSCRIPTEN_KEEPALIVE int ws_insert(const char *id, uint32_t hash, const uint8_t *d, int len) {
  return scene::assets().insertLwi(scene::assetKey(id), hash, d, (size_t)len) ? 1 : 0;
}

// Shortest and longest countdown tick since the last call, in ms (0 if none): packed as min * 65536 + max (each capped at 65535).
EMSCRIPTEN_KEEPALIVE uint32_t ws_tick_stats() {
  uint32_t mn, mx;
  if (!sc.takeTickStats(&mn, &mx)) return 0;
  return (mn > 65535 ? 65535 : mn) << 16 | (mx > 65535 ? 65535 : mx);
}
}
