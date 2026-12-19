#include "Assets.h"
#include <mutex>
#include <stdlib.h>
#include <string.h>
#ifdef ARDUINO_ARCH_ESP32
#include <esp_heap_caps.h>
#endif

namespace scene {
namespace {
constexpr int MAX_ENTRIES = 32;
struct Entry {
  uint32_t key = 0, hash = 0, used = 0;
  uint16_t w = 0, h = 0;
  uint16_t *px = nullptr;
  bool live = false;
};
Entry entries[MAX_ENTRIES];
std::mutex mu;
uint32_t tick = 0;
volatile uint32_t gen = 0;

uint16_t *allocPixels(size_t bytes) {
#ifdef ARDUINO_ARCH_ESP32
  void *p = heap_caps_malloc(bytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
  return static_cast<uint16_t *>(p ? p : heap_caps_malloc(bytes, MALLOC_CAP_8BIT));
#else
  return static_cast<uint16_t *>(malloc(bytes));
#endif
}
void freePixels(uint16_t *p) {
#ifdef ARDUINO_ARCH_ESP32
  heap_caps_free(p);
#else
  free(p);
#endif
}
} // namespace

uint32_t assetKey(const char *id) {
  uint32_t h = 2166136261u;
  for (; *id; id++) h = (h ^ (uint8_t)*id) * 16777619u;
  return h ? h : 1;
}

bool AssetCache::find(uint32_t key, uint32_t hash, AssetView *out) {
  std::lock_guard<std::mutex> lock(mu);
  for (auto &e : entries) {
    if (e.live && e.key == key && e.hash == hash) {
      e.used = ++tick;
      out->w = e.w; out->h = e.h; out->px = e.px;
      return true;
    }
  }
  *out = AssetView();
  return false;
}

bool AssetCache::insertLwi(uint32_t key, uint32_t hash, const uint8_t *d, size_t len) {
  if (len < 8 || memcmp(d, "LWI1", 4)) return false;
  const uint16_t w = d[4] | (d[5] << 8), h = d[6] | (d[7] << 8);
  if (!w || !h || w > ASSET_MAX_W || h > ASSET_MAX_H || len != 8 + (size_t)w * h * 2) return false;
  uint16_t *px = allocPixels((size_t)w * h * 2);
  if (!px) return false;
  for (size_t i = 0; i < (size_t)w * h; i++) px[i] = d[8 + 2 * i] | (d[9 + 2 * i] << 8);
  std::lock_guard<std::mutex> lock(mu);
  Entry *slot = nullptr;
  for (auto &e : entries) if (e.live && e.key == key) slot = &e;
  if (!slot) for (auto &e : entries) if (!e.live) { slot = &e; break; }
  if (!slot) { // full: evict the least recently used
    slot = &entries[0];
    for (auto &e : entries) if (e.used < slot->used) slot = &e;
  }
  if (slot->px) freePixels(slot->px);
  slot->key = key; slot->hash = hash; slot->w = w; slot->h = h; slot->px = px; slot->live = true; slot->used = ++tick;
  gen = gen + 1;
  return true;
}

uint32_t AssetCache::generation() const { return gen; }

void AssetCache::clear() {
  std::lock_guard<std::mutex> lock(mu);
  for (auto &e : entries) { if (e.px) freePixels(e.px); e = Entry(); }
  gen = gen + 1;
}

AssetCache &assets() {
  static AssetCache c;
  return c;
}

} // namespace scene
