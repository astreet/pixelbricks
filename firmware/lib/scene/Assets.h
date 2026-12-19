// Small image cache for the `image` scene node. Images arrive as "LWI1" blobs: magic 'LWI1', uint16 w, uint16 h (little
// endian), then w*h RGB565 little-endian pixels; 0x0000 is transparent (the display background is black anyway).
// Pixel storage lives in PSRAM on the device. Thread safe: the fetch task inserts, the render loop reads.
#pragma once
#include <stddef.h>
#include <stdint.h>

namespace scene {

constexpr int ASSET_ID_MAX = 40;
constexpr int ASSET_MAX_W = 128, ASSET_MAX_H = 64;

uint32_t assetKey(const char *id); // hash of the asset id

struct AssetView {
  uint16_t w = 0, h = 0;
  const uint16_t *px = nullptr;
};

class AssetCache {
public:
  // Returns false (and a zeroed view) if no image with this key AND hash is cached.
  bool find(uint32_t key, uint32_t hash, AssetView *out);
  // Stores a blob, replacing any entry with the same key (evicting the least recently used if full). False if malformed.
  bool insertLwi(uint32_t key, uint32_t hash, const uint8_t *data, size_t len);
  // Bumped on every insert, so the renderer knows to redraw when an image it was waiting for arrives.
  uint32_t generation() const;
  void clear();
};

AssetCache &assets();

} // namespace scene
