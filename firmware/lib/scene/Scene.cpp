#include "Scene.h"
#include "Fonts.h"
#include <Fonts/TomThumb.h>
#include <math.h>
#include <stdio.h>
#include <string.h>
#ifdef ARDUINO_ARCH_ESP32
#include <esp_heap_caps.h>
#endif
#include "glcdfont.c" // the classic 5x7 font from Adafruit GFX (BSD), included directly: the library keeps its copy static
#include "Coast.h"
#include "Land.h"
#include <algorithm>

namespace scene {
namespace {

// ---- fonts ---------------------------------------------------------------------------------------------------------
int computeAscent(const GFXfont *f) {
  int a = 0;
  for (int c = f->first; c <= f->last; c++) {
    int up = -f->glyph[c - f->first].yOffset;
    if (up > a) a = up;
  }
  return a;
}

FontInfo FONTS[] = {
    {"tiny", &TomThumb, 0, 0},
    {"small", nullptr, 0, 8},
    {"medium", &FONT_MEDIUM, 0, 0},
    {"large", &FONT_LARGE, 0, 0},
};
bool fontsReady = false;
void initFonts() {
  if (fontsReady) return;
  for (auto &f : FONTS) {
    if (f.gfx) {
      f.ascent = computeAscent(f.gfx);
      f.lineHeight = f.gfx->yAdvance;
    }
  }
  fontsReady = true;
}

int glyphAdvance(const FontInfo &f, uint8_t c) {
  if (!f.gfx) return 6;
  if (c < f.gfx->first || c > f.gfx->last) return 0;
  return f.gfx->glyph[c - f.gfx->first].xAdvance;
}

struct Clip { int x0, y0, x1, y1; }; // [x0,x1) x [y0,y1)

inline void put(Adafruit_GFX &g, const Clip &c, int x, int y, uint16_t col) {
  if (x >= c.x0 && x < c.x1 && y >= c.y0 && y < c.y1) g.drawPixel(x, y, col);
}

// Draws one glyph with its line box's top-left at (x, top). Returns the advance.
int drawGlyph(Adafruit_GFX &g, const Clip &clip, const FontInfo &f, uint8_t c, int x, int top, uint16_t col) {
  if (!f.gfx) {
    for (int i = 0; i < 5; i++) {
      uint8_t line = font[c * 5 + i];
      for (int j = 0; j < 8; j++, line >>= 1)
        if (line & 1) put(g, clip, x + i, top + j, col);
    }
    return 6;
  }
  const GFXfont *gf = f.gfx;
  if (c < gf->first || c > gf->last) return 0;
  const GFXglyph *gl = &gf->glyph[c - gf->first];
  const uint8_t *bm = gf->bitmap + gl->bitmapOffset;
  uint8_t bits = 0, bit = 0;
  uint16_t bo = 0;
  const int baseline = top + f.ascent;
  for (int yy = 0; yy < gl->height; yy++) {
    for (int xx = 0; xx < gl->width; xx++) {
      if (!(bit++ & 7)) bits = bm[bo++];
      else bits <<= 1;
      if (bits & 0x80) put(g, clip, x + gl->xOffset + xx, baseline + gl->yOffset + yy, col);
    }
  }
  return gl->xAdvance;
}

int drawText(Adafruit_GFX &g, const Clip &clip, const FontInfo &f, const char *s, int x, int top, uint16_t col) {
  int cx = x;
  for (; *s; s++) {
    if (cx >= clip.x1) break; // everything further right is clipped
    cx += drawGlyph(g, clip, f, (uint8_t)*s, cx, top, col);
  }
  return cx - x;
}

// ---- parsing -------------------------------------------------------------------------------------------------------
uint16_t rgb565(uint8_t r, uint8_t gg, uint8_t b) { return ((r & 0xF8) << 8) | ((gg & 0xFC) << 3) | (b >> 3); }

uint16_t parseColor(JsonVariantConst v, uint16_t dflt) {
  const char *s = v.is<const char *>() ? v.as<const char *>() : nullptr;
  if (!s || s[0] != '#' || strlen(s) != 7) return dflt;
  char *end = nullptr;
  unsigned long n = strtoul(s + 1, &end, 16);
  if (!end || *end) return dflt;
  return rgb565((n >> 16) & 0xFF, (n >> 8) & 0xFF, n & 0xFF);
}

int16_t clamp16(int v) { return v < -4096 ? -4096 : v > 4096 ? 4096 : v; }

inline uint32_t fnv(uint32_t h, uint32_t v) { return (h ^ v) * 16777619u; }

// Whole pixels a node has drifted `el` ms after the scene loaded, at v px/s.
inline int drift(float v, uint32_t el, float frac = 0) { return (v == 0 && frac == 0) ? 0 : (int)lroundf(frac + v * (float)el / 1000.0f); }

// Seconds left until a countdown's target (rounded up, never negative), given the device clock and its offset to the server's.
inline int countdownSecs(int64_t targetEpochMs, uint32_t nowMs, int64_t epochOffsetMs) {
  int64_t rem = targetEpochMs - ((int64_t)nowMs + epochOffsetMs);
  return rem <= 0 ? 0 : (int)((rem + 999) / 1000);
}

// Replace "{n}" in fmt with the number; writes into out (size cap).
void formatCountdown(const char *fmt, int n, char *out, size_t cap) {
  size_t o = 0;
  for (const char *c = fmt; *c && o + 1 < cap; c++) {
    if (c[0] == '{' && c[1] == 'n' && c[2] == '}') {
      o += snprintf(out + o, cap - o, "%d", n);
      c += 2;
    } else {
      out[o++] = *c;
    }
  }
  out[o < cap ? o : cap - 1] = 0;
}

// Current scroll offset in whole pixels for text of width tw in a box of width nd.w, el ms after the scene loaded.
// For Loop the offset runs 0..period-1 (the text is drawn repeatedly, `period` apart); for Bounce/Jump it runs 0..tw-w.
constexpr int PANEL_SEAM_ROW = 32;          // first row of the panel's bottom half (1/32 scan of 64 rows)
constexpr float MAX_SPEED_ONE_HALF = 30.0f;  // px/s for a node wholly in one half (no seam to shear)

int scrollOffset(const Node &nd, int tw, uint32_t el, int *periodOut) {
  const uint32_t sp1000 = (uint32_t)(nd.speed * 1000.0f);
  if (sp1000 == 0) return 0;
  const uint32_t p0 = nd.pauseMs, p1 = nd.pauseEndMs;
  auto px = [&](uint32_t ms) { return (int)(((uint64_t)ms * sp1000) / 1000000); };
  auto ms = [&](int pixels) { return (uint32_t)(((uint64_t)pixels * 1000000 + sp1000 - 1) / sp1000); };
  if (nd.mode == ScrollMode::Loop) {
    int period = tw + nd.gap;
    if (periodOut) *periodOut = period;
    uint32_t cycle = p0 + ms(period);
    if (nd.passes && el >= cycle * nd.passes) return 0;   // done: at rest at the start
    uint32_t phase = el % cycle;
    return phase < p0 ? 0 : px(phase - p0) % period;
  }
  const int D = tw - nd.w;
  if (D <= 0) return 0;
  const uint32_t T = ms(D);
  if (nd.mode == ScrollMode::Jump) {
    if (nd.passes && el >= (p0 + T + p1) * nd.passes) return 0;
    uint32_t phase = el % (p0 + T + p1);
    return phase < p0 ? 0 : phase < p0 + T ? px(phase - p0) : D;
  }
  if (nd.passes && el >= (p0 + T + p1 + T) * nd.passes) return 0;
  uint32_t phase = el % (p0 + T + p1 + T); // Bounce
  if (phase < p0) return 0;
  if (phase < p0 + T) return px(phase - p0);
  if (phase < p0 + T + p1) return D;
  int back = px(phase - p0 - T - p1);
  return back > D ? 0 : D - back;
}

// ---- globe ---------------------------------------------------------------------------------------------------------
constexpr float DEG = 3.14159265f / 180.0f;

Vec3 unitVec(float latDeg, float lonDeg) {
  const float la = latDeg * DEG, lo = lonDeg * DEG;
  return {cosf(la) * cosf(lo), cosf(la) * sinf(lo), sinf(la)};
}
inline float dot(const Vec3 &a, const Vec3 &b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
inline Vec3 cross(const Vec3 &a, const Vec3 &b) { return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x}; }
inline Vec3 norm(const Vec3 &a) { float l = sqrtf(dot(a, a)); return l > 1e-6f ? Vec3{a.x / l, a.y / l, a.z / l} : Vec3{1, 0, 0}; }

// Along the great circle from a to b, fraction t (spherical linear interpolation).
Vec3 slerp(const Vec3 &a, const Vec3 &b, float t) {
  float d = dot(a, b);
  d = d > 1 ? 1 : d < -1 ? -1 : d;
  const float om = acosf(d);
  if (om < 1e-4f) return a;
  const float s = sinf(om), ka = sinf((1 - t) * om) / s, kb = sinf(t * om) / s;
  return norm({a.x * ka + b.x * kb, a.y * ka + b.y * kb, a.z * ka + b.z * kb});
}

// Coastline points as unit vectors, and each line's bounding cap on the sphere (centre, angular radius) so lines that
// cannot be on screen are skipped without projecting their points; worked out once (PSRAM on the device).
Vec3 *coastVecs = nullptr;
struct Cap { Vec3 c; float r; };
Cap *coastCaps = nullptr;
bool coastReady() {
  if (coastVecs && coastCaps) return true;
#ifdef ARDUINO_ARCH_ESP32
  coastVecs = static_cast<Vec3 *>(heap_caps_malloc(sizeof(Vec3) * COAST_POINTS, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
  coastCaps = static_cast<Cap *>(heap_caps_malloc(sizeof(Cap) * COAST_LINES, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
#else
  coastVecs = static_cast<Vec3 *>(malloc(sizeof(Vec3) * COAST_POINTS));
  coastCaps = static_cast<Cap *>(malloc(sizeof(Cap) * COAST_LINES));
#endif
  if (!coastVecs || !coastCaps) return false;
  for (int i = 0; i < COAST_POINTS; i++) coastVecs[i] = unitVec(COAST[i][0] / 100.0f, COAST[i][1] / 100.0f);
  for (int l = 0; l < COAST_LINES; l++) {
    const int a = COAST_START[l], b = l + 1 < COAST_LINES ? COAST_START[l + 1] : COAST_POINTS;
    Vec3 m{0, 0, 0};
    for (int i = a; i < b; i++) m = {m.x + coastVecs[i].x, m.y + coastVecs[i].y, m.z + coastVecs[i].z};
    m = norm(m);
    float r = 0;
    for (int i = a; i < b; i++) r = std::max(r, acosf(std::max(-1.0f, std::min(1.0f, dot(m, coastVecs[i])))));
    coastCaps[l] = {m, r};
  }
  return true;
}

int parsePoints(JsonArrayConst arr, Vec3 *out, int max) {
  int n = 0;
  for (JsonArrayConst p : arr) {
    if (n >= max) break;
    if (p.size() == 2) out[n++] = unitVec(p[0].as<float>(), p[1].as<float>());
  }
  return n;
}

} // namespace

// ---- font API ------------------------------------------------------------------------------------------------------
int fontCount() { return sizeof(FONTS) / sizeof(FONTS[0]); }
const FontInfo &fontAt(int i) { initFonts(); return FONTS[i]; }
int fontIndexByName(const char *name) {
  for (int i = 0; i < fontCount(); i++)
    if (name && !strcmp(FONTS[i].name, name)) return i;
  return -1;
}
int textWidth(const FontInfo &f, const char *s) {
  int w = 0;
  for (; *s; s++) w += glyphAdvance(f, (uint8_t)*s);
  return w;
}

int leftBearing(const FontInfo &f, uint8_t c) {
  if (!f.gfx) { // classic 5x7: columns are stored as bytes; find the first non-empty one
    for (int i = 0; i < 5; i++) if (font[c * 5 + i]) return i;
    return 0;
  }
  if (c < f.gfx->first || c > f.gfx->last) return 0;
  return f.gfx->glyph[c - f.gfx->first].xOffset;
}

// ---- Scene ---------------------------------------------------------------------------------------------------------
bool Scene::allocate() {
  if (nodes_ && scratch_) return true;
  const size_t bytes = sizeof(Node) * MAX_NODES;
#ifdef ARDUINO_ARCH_ESP32
  auto alloc = [&]() -> Node * {
    void *p = heap_caps_malloc(bytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    return static_cast<Node *>(p ? p : heap_caps_malloc(bytes, MALLOC_CAP_8BIT));
  };
#else
  auto alloc = [&]() -> Node * { return static_cast<Node *>(malloc(bytes)); };
#endif
  if (!nodes_) nodes_ = alloc();
  if (!scratch_) scratch_ = alloc();
  auto big = [](size_t bytes) -> void * {
#ifdef ARDUINO_ARCH_ESP32
    void *p = heap_caps_malloc(bytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    return p ? p : heap_caps_malloc(bytes, MALLOC_CAP_8BIT);
#else
    return malloc(bytes);
#endif
  };
  if (!globe_) globe_ = static_cast<GlobeData *>(big(sizeof(GlobeData)));
  if (!globeScratch_) globeScratch_ = static_cast<GlobeData *>(big(sizeof(GlobeData)));
  if (!styles_) styles_ = static_cast<GlobeStyle *>(big(sizeof(GlobeStyle) * GLOBE_STYLES_MAX));
  if (!stylesScratch_) stylesScratch_ = static_cast<GlobeStyle *>(big(sizeof(GlobeStyle) * GLOBE_STYLES_MAX));
  return nodes_ && scratch_ && globe_ && globeScratch_ && styles_ && stylesScratch_;
}

bool Scene::load(JsonObjectConst root, uint32_t nowMs, const char **err) {
  initFonts();
  auto fail = [&](const char *m) { if (err) *err = m; return false; };
  if (!allocate()) return fail("out of memory");
  JsonArrayConst nodes = root["nodes"].as<JsonArrayConst>();
  if (nodes.isNull()) return fail("no nodes array");
  if ((int)nodes.size() > MAX_NODES) return fail("too many nodes");

  // Parse into a scratch copy of the counters first; commit only when everything is valid.
  Node *scratch = scratch_;
  int n = 0, skipped = 0, nStyles = 0;
  // the scene's globe data, shared by its globe nodes
  JsonObjectConst gd = root["globe"].as<JsonObjectConst>();
  const bool haveData = !gd.isNull() && coastReady();
  if (haveData) {
    GlobeData &d = *globeScratch_;
    d = GlobeData();
    if (gd["from"].size() == 2) { d.hasFrom = true; d.from = unitVec(gd["from"][0].as<float>(), gd["from"][1].as<float>()); }
    if (gd["to"].size() == 2) { d.hasTo = true; d.to = unitVec(gd["to"][0].as<float>(), gd["to"][1].as<float>()); }
    d.nFlown = parsePoints(gd["flown"], d.flown, GLOBE_PATH_MAX);
    d.nAhead = parsePoints(gd["ahead"], d.ahead, GLOBE_PATH_MAX);
    d.nMarks = parsePoints(gd["marks"], d.marks, GLOBE_MARKS_MAX);
    int li = 0;
    for (JsonVariantConst l : gd["mark_labels"].as<JsonArrayConst>()) {
      if (li >= GLOBE_MARKS_MAX) break;
      strncpy(d.markLabel[li], l | "", sizeof d.markLabel[li] - 1);
      li++;
    }
    d.aheadDotted = gd["ahead_dotted"] | false;
    if (gd["plane"].size() == 2) { d.hasPlane = true; d.plane = unitVec(gd["plane"][0].as<float>(), gd["plane"][1].as<float>()); }
    strncpy(d.planeLabel, gd["plane_label"] | "", sizeof d.planeLabel - 1);
  }
  for (JsonObjectConst o : nodes) {
    const char *t = o["type"] | "";
    Node &nd = scratch[n];
    nd = Node();
    if (!strcmp(t, "rect")) nd.type = Type::Rect;
    else if (!strcmp(t, "line")) nd.type = Type::Line;
    else if (!strcmp(t, "text")) nd.type = Type::Text;
    else if (!strcmp(t, "marquee")) nd.type = Type::Marquee;
    else if (!strcmp(t, "image")) nd.type = Type::Image;
    else if (!strcmp(t, "countdown")) nd.type = Type::Countdown;
    else if (!strcmp(t, "dim")) nd.type = Type::Dim;
    else if (!strcmp(t, "globe") && haveData && nStyles < GLOBE_STYLES_MAX) nd.type = Type::Globe;   // needs the scene's globe data
    else { skipped++; continue; } // unknown type: ignore for forward compatibility
    if (const char *id = o["id"] | (const char *)nullptr) {
      uint32_t h = 2166136261u;
      for (const char *c = id; *c; c++) h = (h ^ (uint8_t)*c) * 16777619u;
      nd.idHash = h;
    }
    nd.x = clamp16(o["x"] | 0);
    nd.y = clamp16(o["y"] | 0);
    nd.w = clamp16(o["w"] | 0);
    nd.h = clamp16(o["h"] | 0);
    nd.x2 = clamp16(o["x2"] | 0);
    nd.y2 = clamp16(o["y2"] | 0);
    nd.color = parseColor(o["color"], 0xFFFF);
    if (o["fill"].is<const char *>()) { nd.hasFill = true; nd.fill = parseColor(o["fill"], 0); }
    if (o["border"].is<const char *>()) { nd.hasBorder = true; nd.border = parseColor(o["border"], 0xFFFF); }
    int fi = fontIndexByName(o["font"] | "small");
    nd.font = fi < 0 ? 1 : fi;
    const char *al = o["align"] | "left";
    nd.align = !strcmp(al, "right") ? Align::Right : !strcmp(al, "center") ? Align::Center : Align::Left;
    if (nd.type == Type::Image) {
      const char *id = o["asset"] | "";
      if (!*id || strlen(id) > ASSET_ID_MAX) { skipped++; continue; }
      strncpy(nd.asset, id, ASSET_ID_MAX);
      nd.assetKey = assetKey(nd.asset);
      nd.assetHash = (uint32_t)strtoul(o["hash"] | "0", nullptr, 16);
    }
    const char *txt = o["text"] | "";
    strncpy(nd.text, txt, MAX_TEXT);
    nd.text[MAX_TEXT] = 0;
    nd.vx = o["vx_px_s"] | 0.0f;
    nd.vy = o["vy_px_s"] | 0.0f;
    nd.xf = o["xf"] | 0.0f;
    nd.yf = o["yf"] | 0.0f;
    if (nd.type == Type::Countdown) {
      nd.targetEpochMs = o["target_ms"].as<int64_t>();
      strncpy(nd.asset, o["done_text"] | "", ASSET_ID_MAX); // text shown once it reaches zero (empty: nothing)
    }
    if (nd.type == Type::Dim) {
      float amount = o["amount"] | 0.5f; // 0 = leave as is, 1 = black
      if (amount < 0) amount = 0;
      if (amount > 1) amount = 1;
      nd.dimK = (uint16_t)((1.0f - amount) * 256.0f + 0.5f);
    }
    nd.speed = o["speed_px_s"] | 0.0f;
    if (nd.speed < 0) nd.speed = 0;
    {
      // The motion budget is about seam shear: the panel scans its two halves (rows 0-31, 32-63) separately, so a moving
      // shape that spans both tears at the seam above ~10 px/s. A node wholly inside one half has no seam to tear at, so
      // it may move up to MAX_SPEED_ONE_HALF.
      const int top = nd.y, bottom = nd.y + (nd.h > 0 ? nd.h : fontAt(nd.font).lineHeight);
      const bool crosses = top < PANEL_SEAM_ROW && bottom > PANEL_SEAM_ROW;
      const float cap = crosses ? maxMotion_ : std::max(maxMotion_, MAX_SPEED_ONE_HALF);
      if (nd.speed > cap) nd.speed = cap;
    }
    nd.gap = clamp16(o["gap"] | 12);
    if (nd.gap < 0) nd.gap = 0;
    nd.leftward = strcmp(o["dir"] | "left", "right") != 0;
    const char *ov = o["overflow"] | "scroll";
    nd.scroll = nd.type == Type::Marquee || !strcmp(ov, "scroll");
    const bool marquee = nd.type == Type::Marquee;
    const char *md = o["mode"] | (marquee ? "loop" : "bounce");
    nd.mode = !strcmp(md, "loop") ? ScrollMode::Loop : !strcmp(md, "jump") ? ScrollMode::Jump : ScrollMode::Bounce;
    if (nd.speed <= 0 && nd.scroll) nd.speed = maxMotion_ < 10.0f ? maxMotion_ : 10.0f; // default scroll speed
    const unsigned dflt = marquee && nd.mode == ScrollMode::Loop ? 0 : 1000; // a bare marquee keeps its old no-pause behaviour
    nd.pauseMs = o["pause_ms"] | dflt;
    nd.pauseEndMs = o["pause_end_ms"] | (unsigned)nd.pauseMs;
    if (nd.pauseMs > 60000) nd.pauseMs = 60000;
    if (nd.pauseEndMs > 60000) nd.pauseEndMs = 60000;
    nd.passes = o["passes"] | 0;   // scrolling text: stop at its start after this many times through (0 = for ever)
    nd.blinkOn = o["blink_on_ms"] | 0;
    nd.blinkOff = o["blink_off_ms"] | 0;
    if (o["show_ms"].is<JsonArrayConst>() && o["show_ms"].size() == 2) {
      nd.showFrom = o["show_ms"][0] | 0u;
      nd.showTo = o["show_ms"][1] | 0u;
    }
    nd.showPeriod = o["show_period_ms"] | 0u;
    if (nd.type == Type::Globe) { // x, y: centre; w: radius; its look is a style in the table, what it shows the scene's globe data
      const GlobeData &d = *globeScratch_;
      GlobeStyle &st = stylesScratch_[nStyles];
      st = GlobeStyle();
      nd.globe = (uint8_t)nStyles++;
      st.from = o["from"].size() == 2 ? unitVec(o["from"][0].as<float>(), o["from"][1].as<float>()) : d.from;
      st.to = o["to"].size() == 2 ? unitVec(o["to"][0].as<float>(), o["to"][1].as<float>()) : (d.hasTo ? d.to : st.from);
      st.holdMs = o["hold_ms"] | 1500u;
      if (o["ocean"].is<const char *>()) { st.hasOcean = true; st.ocean = parseColor(o["ocean"], 0); }
      if (o["land"].is<const char *>()) { st.hasLand = true; st.land = parseColor(o["land"], 0); }
      st.coast = parseColor(o["coast"], 0x4208);
      st.hasRim = !o["rim"].is<bool>() || o["rim"].as<bool>();     // "rim": false for none
      st.rim = parseColor(o["rim"], st.coast);
      st.flownC = parseColor(o["flown_color"], 0xFFFF);
      st.aheadC = parseColor(o["ahead_color"], st.coast);
      st.markC = parseColor(o["mark_color"], 0xFFFF);
      st.planeC = parseColor(o["plane_color"], 0xF800);
      st.gridC = parseColor(o["grid_color"], st.coast);
      st.gridDeg = o["grid_deg"] | 0u;
      st.coastEvery = o["coast_every"] | 1u;
      if (st.coastEvery < 1) st.coastEvery = 1;
      st.limb = o["limb"] | false;
      st.aa = o["aa"] | false;
      st.drawOn = o["draw_on"] | false;
      const char *al2 = o["align"] | "north";
      st.align = !strcmp(al2, "route") ? GlobeAlign::Route : !strcmp(al2, "spin") ? GlobeAlign::Spin
               : !strcmp(al2, "heading") ? GlobeAlign::Heading : GlobeAlign::North;
      st.spinDeg = o["spin_deg"] | 360.0f;
      st.endR = clamp16(o["w_end"] | 0);
      if (o["clip"].size() == 4)
        for (int k = 0; k < 4; k++) st.clip[k] = clamp16(o["clip"][k] | 0);
      st.planeBlinkOn = o["plane_blink_on_ms"] | 0u;
      st.planeBlinkOff = o["plane_blink_off_ms"] | 0u;
    }
    n++;
  }
  // Server clock sync. Every sample (server time minus our time on arrival) is short by that scene's delivery delay, so the
  // true offset is the largest recent sample; the max over the last minute is steadier than trusting each scene.
  hasEpoch_ = root["now_ms"].is<int64_t>();
  if (hasEpoch_) {
    const int64_t sample = root["now_ms"].as<int64_t>() - (int64_t)nowMs;
    int slot;
    if (nOff_ < 8) slot = nOff_++;
    else { slot = 0; for (int i = 1; i < 8; i++) if ((int32_t)(offAt_[i] - offAt_[slot]) < 0) slot = i; } // replace the oldest
    offSamples_[slot] = sample;
    offAt_[slot] = nowMs;
    int64_t best = sample;
    for (int i = 0; i < nOff_; i++) if (nowMs - offAt_[i] < 60000 && offSamples_[i] > best) best = offSamples_[i];
    epochOffsetMs_ = best;
  } else {
    epochOffsetMs_ = 0;
  }
  // Animation continuity: a node with the same id and the same animated content keeps its clock, so a live scene update
  // (a new scene) does not restart scrolling or blinking text. Anything that changed starts fresh.
  for (int i = 0; i < n; i++) {
    Node &nn = scratch[i];
    nn.startMs = nowMs;
    if (nn.type == Type::Countdown && nn.idHash)
      for (int j = 0; j < n_; j++) if (nodes_[j].idHash == nn.idHash && nodes_[j].type == Type::Countdown) { nn.shownSecs = nodes_[j].shownSecs; nn.lastChangeMs = nodes_[j].lastChangeMs; nn.lastTarget = nodes_[j].lastTarget; }
    if (!nn.idHash || nn.vx != 0 || nn.vy != 0) continue; // a moving node restarts from the position the server just sent
    for (int j = 0; j < n_; j++) {
      const Node &old = nodes_[j];
      if (old.idHash == nn.idHash && old.type == nn.type && old.w == nn.w && old.font == nn.font && old.mode == nn.mode &&
          old.speed == nn.speed && old.gap == nn.gap && old.pauseMs == nn.pauseMs && old.pauseEndMs == nn.pauseEndMs &&
          old.passes == nn.passes &&
          old.blinkOn == nn.blinkOn && old.blinkOff == nn.blinkOff && !strcmp(old.text, nn.text)) {
        nn.startMs = old.startMs;
        break;
      }
    }
  }
  // Moving nodes continue from where the server computed them, not from when the scene happened to arrive: advance their clock by
  // the scene's age (its `built_ms` against the synced server clock, capped so a bad clock cannot throw them far).
  ageMsAtLoad_ = 0;
  if (hasEpoch_ && root["built_ms"].is<int64_t>()) {
    int64_t age = ((int64_t)nowMs + epochOffsetMs_) - root["built_ms"].as<int64_t>();
    ageMsAtLoad_ = age < 0 ? 0 : age > 1500 ? 1500 : (int)age;
  }
  for (int i = 0; i < n; i++) if (scratch[i].vx != 0 || scratch[i].vy != 0) scratch[i].startMs = nowMs - ageMsAtLoad_;
  memcpy(nodes_, scratch, sizeof(Node) * n);
  if (haveData) { GlobeData *t = globe_; globe_ = globeScratch_; globeScratch_ = t; }
  if (nStyles) { GlobeStyle *t = styles_; styles_ = stylesScratch_; stylesScratch_ = t; }
  n_ = n;
  skipped_ = skipped;
  bg_ = parseColor(root["bg"], 0);
  // A scene with the same loop length as the last one carries on where the loop was (a live update to a cycling screen
  // must not send it back to its first slide); a different loop starts again from 0.
  const uint32_t loopMs = root["loop_ms"] | 0u;
  if (!(loaded_ && loopMs && loopMs == loopMs_)) loopStartMs_ = nowMs;
  loopMs_ = loopMs;
  loaded_ = true;
  dirty_ = true;
  return true;
}

float Scene::globeTurn(const Node &nd, uint32_t nowMs, float *linear) const {
  if (linear) *linear = 0;
  if (!loopMs_ || !nd.showTo || nd.showTo <= nd.showFrom) return 0;
  const float t0 = (float)nodeClock(nd, nowMs) - (float)nd.showFrom;
  if (linear) { float l = t0 / (float)(nd.showTo - nd.showFrom); *linear = l < 0 ? 0 : l > 1 ? 1 : l; }
  const float hold = styles_[nd.globe].holdMs;
  const float span = (float)(nd.showTo - nd.showFrom) - 2 * hold;
  if (span <= 0) return 0;
  float p = (t0 - hold) / span;
  p = p < 0 ? 0 : p > 1 ? 1 : p;
  return p * p * (3 - 2 * p);   // eased: starts and stops gently
}

namespace {
// An RGB565 colour scaled by k/256 (each channel).
inline uint16_t scale565(uint16_t c, int k) {
  if (k >= 256) return c;
  if (k <= 0) return 0;
  const uint32_t r = ((c >> 11) & 31) * k >> 8, gr = ((c >> 5) & 63) * k >> 8, b = (c & 31) * k >> 8;
  return (uint16_t)((r << 11) | (gr << 5) | b);
}
} // namespace

void Scene::drawGlobe(GFXcanvas16 &g, const Node &nd, uint32_t nowMs) const {
  const GlobeData &d = *globe_;
  const GlobeStyle &st = styles_[nd.globe];
  float lin = 0;
  const float turn = globeTurn(nd, nowMs, &lin);
  // The view centre: along the great circle from `from` to `to`, or (spin) `from` turned about the Earth's axis at a steady rate.
  Vec3 c;
  if (st.align == GlobeAlign::Spin) {
    const float a = -st.spinDeg * DEG * lin, ca = cosf(a), sa = sinf(a);
    c = {st.from.x * ca - st.from.y * sa, st.from.x * sa + st.from.y * ca, st.from.z};
  } else {
    c = slerp(st.from, st.to, turn);
  }
  // Screen axes at the view centre: right = e, up = nth. North up, or with "align": "route" up = the axis the from->to great
  // circle turns about, so the route is a straight line across the middle and the turn spins the globe along it; of the
  // two ways round, the one with north nearer the top (a westbound route then runs right to left).
  Vec3 e, nth;
  Vec3 axis = cross(st.from, st.to);
  if (st.align == GlobeAlign::Route && dot(axis, axis) > 1e-8f) {
    axis = norm(axis);
    if (axis.z < 0) axis = {-axis.x, -axis.y, -axis.z};
    nth = axis;
    e = norm(cross(nth, c));
  } else if (st.align == GlobeAlign::Heading && dot(axis, axis) > 1e-8f) {
    nth = norm(cross(norm(axis), c));        // up = the way along the great circle towards `to`: the plane's view ahead
    e = norm(cross(nth, c));
  } else {
    e = cross({0, 0, 1}, c);                 // east and north (north up on the panel)
    e = dot(e, e) < 1e-8f ? Vec3{0, 1, 0} : norm(e);
    nth = cross(c, e);
  }
  // Zoom: `w_end` at the ends, `w` in the middle, eased between them on a log scale (a steady zoom, not a lurch).
  int R = nd.w;
  if (st.endR > 0 && nd.w > 0) {
    const float mid = 1.0f - (1.0f - 2.0f * turn) * (1.0f - 2.0f * turn);   // 0 at the ends, 1 half way
    R = (int)lroundf(st.endR * powf((float)nd.w / st.endR, mid));
  }
  const int cx = nd.x, cy = nd.y;
  const Clip clip = {st.clip[0], st.clip[1], st.clip[2], st.clip[3]};
  auto proj = [&](const Vec3 &p, int *sx, int *sy, float *depth) {
    *sx = (int)lroundf(cx + R * dot(p, e));
    *sy = (int)lroundf(cy - R * dot(p, nth));
    const float z = dot(p, c);
    if (depth) *depth = z;
    return z > 0;                            // on the side facing us
  };
  // Lines are drawn here (not with GFX) so they keep to the globe's clip box; `every` 2 leaves every other pixel out (dotted).
  // `phase` carries the dot pattern across the segments of one path so it does not restart at each point.
  auto line = [&](int x0, int y0, int x1, int y1, uint16_t col, int every, int &phase) {
    const int dx = abs(x1 - x0), dy = -abs(y1 - y0), sx = x0 < x1 ? 1 : -1, sy = y0 < y1 ? 1 : -1;
    int err = dx + dy;
    for (;;) {
      if (phase++ % every == 0) put(g, clip, x0, y0, col);
      if (x0 == x1 && y0 == y1) break;
      const int e2 = 2 * err;
      if (e2 >= dy) { err += dy; x0 += sx; }
      if (e2 <= dx) { err += dx; y0 += sy; }
    }
    phase--;                                 // the end pixel is the next segment's start: count it once
  };
  // Anti-aliased ("aa"): a line between two pixels lights both in proportion, so slow movement fades across instead of
  // jumping a whole pixel. Each pixel keeps the brighter of what is there and the new colour (per channel), so the shared
  // end of two segments is not drawn twice as bright.
  auto plotA = [&](int x, int y, uint16_t col, float a) {
    if (a <= 0.02f || x < clip.x0 || x >= clip.x1 || y < clip.y0 || y >= clip.y1 || x < 0 || y < 0 || x >= g.width() || y >= g.height()) return;
    const uint16_t s = scale565(col, (int)(a * 256)), o = g.getPixel(x, y);
    g.drawPixel(x, y, std::max(s & 0xF800, o & 0xF800) | std::max(s & 0x07E0, o & 0x07E0) | std::max(s & 0x001F, o & 0x001F));
  };
  auto lineA = [&](float x0, float y0, float x1, float y1, uint16_t col) {   // Xiaolin Wu
    const bool steep = fabsf(y1 - y0) > fabsf(x1 - x0);
    if (steep) { std::swap(x0, y0); std::swap(x1, y1); }
    if (x0 > x1) { std::swap(x0, x1); std::swap(y0, y1); }
    const float grad = x1 - x0 < 1e-6f ? 0 : (y1 - y0) / (x1 - x0);
    const int xs = (int)lroundf(x0), xe = (int)lroundf(x1);
    float y = y0 + grad * (xs - x0);
    for (int x = xs; x <= xe; x++, y += grad) {
      const int yi = (int)floorf(y);
      const float f = y - yi;
      if (steep) { plotA(yi, x, col, 1 - f); plotA(yi + 1, x, col, f); }
      else { plotA(x, yi, col, 1 - f); plotA(x, yi + 1, col, f); }
    }
  };
  auto pathA = [&](const Vec3 *pts, int n, uint16_t col, bool limb) {
    float px = 0, py = 0;
    bool prev = false;
    for (int k = 0; k < n; k++) {
      const float sx = cx + R * dot(pts[k], e), sy = cy - R * dot(pts[k], nth), z = dot(pts[k], c);
      const bool vis = z > 0;
      const uint16_t cc = limb ? scale565(col, (int)(48 + 208 * z)) : col;
      if (vis && prev) lineA(px, py, sx, sy, cc);
      else if (vis) {                        // a lone point: spread over the four pixels around it
        const int xi = (int)floorf(sx), yi = (int)floorf(sy);
        const float fx = sx - xi, fy = sy - yi;
        plotA(xi, yi, cc, (1 - fx) * (1 - fy)); plotA(xi + 1, yi, cc, fx * (1 - fy));
        plotA(xi, yi + 1, cc, (1 - fx) * fy); plotA(xi + 1, yi + 1, cc, fx * fy);
      }
      px = sx; py = sy; prev = vis;
    }
  };
  // A polyline over the globe. With `limb` its colour fades towards the globe's edge (bright facing us, dim side-on).
  auto path = [&](const Vec3 *pts, int n, uint16_t col, int every, bool limb) {
    if (st.aa && every == 1) { pathA(pts, n, col, limb); return; }
    int px = 0, py = 0, phase = 0;
    bool prev = false;
    for (int k = 0; k < n; k++) {
      int sx, sy;
      float z;
      const bool vis = proj(pts[k], &sx, &sy, &z);
      const uint16_t cc = limb ? scale565(col, (int)(48 + 208 * z)) : col;
      if (vis && prev) line(px, py, sx, sy, cc, every, phase);
      else if (vis && phase++ % every == 0) put(g, clip, sx, sy, cc);
      px = sx; py = sy; prev = vis;
    }
  };
  if (st.hasOcean)
    for (int y = -R; y <= R; y++)
      for (int x = -R; x <= R; x++)
        if (x * x + y * y <= R * R) put(g, clip, cx + x, cy + y, st.ocean);
  if (st.gridDeg) { // latitude and longitude lines, as short polylines built on the fly
    Vec3 pts[73];
    for (int lon = -180; lon < 180; lon += st.gridDeg) {
      int n = 0;
      for (int lat = -90; lat <= 90; lat += 5) pts[n++] = unitVec((float)lat, (float)lon);
      path(pts, n, st.gridC, 1, st.limb);
    }
    for (int lat = -90 + st.gridDeg; lat < 90; lat += st.gridDeg) {
      int n = 0;
      for (int lon = -180; lon <= 180; lon += 5) pts[n++] = unitVec((float)lat, (float)lon);
      path(pts, n, st.gridC, 1, st.limb);
    }
  }
  if (st.hasLand) { // over the grid, so the grid shows on the sea only; each pixel of the disc (inside the clip box) back onto the Earth, then looked up in the land bitmap
    const int x0 = std::max(clip.x0, cx - R), x1 = std::min(clip.x1, cx + R + 1);
    const int y0 = std::max(clip.y0, cy - R), y1 = std::min(clip.y1, cy + R + 1);
    const float inv = 1.0f / R;
    for (int sy = y0; sy < y1; sy++) {
      const float v = (cy - sy) * inv;
      for (int sx = x0; sx < x1; sx++) {
        const float u = (sx - cx) * inv, w2 = 1 - u * u - v * v;
        if (w2 < 0) continue;
        const float w = sqrtf(w2);
        const Vec3 p = {u * e.x + v * nth.x + w * c.x, u * e.y + v * nth.y + w * c.y, u * e.z + v * nth.z + w * c.z};
        const float lat = asinf(std::max(-1.0f, std::min(1.0f, p.z))) / DEG, lon = atan2f(p.y, p.x) / DEG;
        const int row = std::min(LAND_ROWS - 1, std::max(0, (int)((90 - lat) / LAND_CELL_DEG)));
        const int col = std::min(LAND_COLS - 1, std::max(0, (int)((lon + 180) / LAND_CELL_DEG)));
        const int i = row * LAND_COLS + col;
        if (LAND[i >> 3] & (0x80 >> (i & 7))) put(g, clip, sx, sy, st.land);
      }
    }
  }
  {
    // Level of detail: the coarsest whose simplification stays under 3/4 px at this radius.
    int lv = 0;
    while (lv + 1 < COAST_LEVELS && COAST_LEVEL_DEG[lv + 1] * DEG * R <= 0.75f) lv++;
    // What part of the Earth can be on screen: within `vis` (radians) of the view centre, the facing half at most.
    const int fx = std::max(abs(clip.x0 - cx), abs(std::min(clip.x1, 4096) - cx));
    const int fy = std::max(abs(clip.y0 - cy), abs(std::min(clip.y1, 4096) - cy));
    const float far = sqrtf((float)fx * fx + (float)fy * fy);
    const float vis = far >= R ? 1.5708f : asinf(far / R);
    for (int l = COAST_LEVEL_LINE[lv]; l < COAST_LEVEL_LINE[lv + 1]; l++) {
      const Cap &cp = coastCaps[l];
      if (acosf(std::max(-1.0f, std::min(1.0f, dot(cp.c, c)))) > vis + cp.r) continue;   // wholly out of view
      const int a = COAST_START[l], b = l + 1 < COAST_LINES ? COAST_START[l + 1] : COAST_POINTS;
      path(coastVecs + a, b - a, st.coast, st.coastEvery, st.limb);
    }
  }
  if (st.hasRim) { // the rim: the globe's edge, where it is inside the clip box
    int x = R, y = 0, err = 1 - R;
    while (x >= y) {
      const int pts[8][2] = {{x, y}, {y, x}, {-y, x}, {-x, y}, {-x, -y}, {-y, -x}, {y, -x}, {x, -y}};
      for (auto &p : pts) put(g, clip, cx + p[0], cy + p[1], st.rim);
      y++;
      if (err < 0) err += 2 * y + 1; else { x--; err += 2 * (y - x) + 1; }
    }
  }
  // draw_on: the flown track grows with the turn (all of it by the end); the way ahead and the plane come once it is drawn
  const bool drawn = !st.drawOn || turn >= 0.999f;
  const int nFlown = st.drawOn ? (int)lroundf(d.nFlown * turn) : d.nFlown;
  if (drawn) path(d.ahead, d.nAhead, st.aheadC, d.aheadDotted ? 2 : 1, false);
  path(d.flown, nFlown, st.flownC, 1, false);
  const FontInfo &tiny = fontAt(0);
  int mx[GLOBE_MARKS_MAX], my[GLOBE_MARKS_MAX];
  bool mv[GLOBE_MARKS_MAX];
  for (int k = 0; k < d.nMarks; k++) mv[k] = proj(d.marks[k], &mx[k], &my[k], nullptr);
  for (int k = 0; k < d.nMarks; k++) {
    if (!mv[k]) continue;
    const int sx = mx[k], sy = my[k];
    for (int yy = 0; yy < 2; yy++) for (int xx = 0; xx < 2; xx++) put(g, clip, sx + xx, sy + yy, st.markC);   // airports: 2x2, the plane is 1 px
    if (!d.markLabel[k][0] || sx < clip.x0 || sx >= clip.x1 || sy < clip.y0 || sy >= clip.y1) continue;   // no label for a mark off screen
    // Its code beside it, on the side away from the other mark (the route leaves the other way), 2 px clear; if that
    // side runs out of the box, above or below it instead (again away from the other mark).
    const int tw = textWidth(tiny, d.markLabel[k]), ink = tw - 1;   // the advance includes a blank column
    const int o = d.nMarks == 2 ? 1 - k : -1;
    const int ox = o >= 0 ? mx[o] : sx - 1, oy = o >= 0 ? my[o] : sy;
    int lx, ly = sy - 2;
    const int rightX = sx + 4, leftX = sx - 2 - ink;
    if (ox <= sx && rightX + ink <= clip.x1) lx = rightX;
    else if (ox > sx && leftX >= clip.x0) lx = leftX;
    else {
      lx = sx + 1 - ink / 2;
      if (lx + ink > clip.x1 - 1) lx = clip.x1 - 1 - ink;   // kept inside the box
      if (lx < clip.x0) lx = clip.x0;
      ly = oy >= sy ? sy - 7 : sy + 4;
    }
    drawText(g, clip, tiny, d.markLabel[k], lx, ly, st.markC);
  }
  if (d.hasPlane && drawn) {
    const uint32_t el = nowMs - nd.startMs;
    const bool on = !(st.planeBlinkOn && st.planeBlinkOff) || (el % (st.planeBlinkOn + st.planeBlinkOff)) < st.planeBlinkOn;
    int sx, sy;
    const bool vis = proj(d.plane, &sx, &sy, nullptr);
    if (on && vis) put(g, clip, sx, sy, st.planeC);
    if (vis && d.planeLabel[0] && sx >= clip.x0 && sx < clip.x1 && sy >= clip.y0 && sy < clip.y1) {
      // Steady, beside the dot and off the route's line: which way the route runs on screen here, from its direction at
      // the plane (towards the destination) taken onto the screen's axes exactly, not from rounded pixels (which flip
      // from frame to frame on a small globe and make the label jump)
      const Vec3 t = cross(cross(d.plane, d.to), d.plane);
      const float across = dot(t, t) > 1e-12f ? fabsf(dot(t, e)) : 1, updown = dot(t, t) > 1e-12f ? fabsf(dot(t, nth)) : 0;
      const int ink = textWidth(tiny, d.planeLabel) - 1;
      int lx, ly;
      if (across >= updown) {                 // route across: above the dot, else below
        lx = std::min(std::max(sx - ink / 2, clip.x0), clip.x1 - 1 - ink);
        ly = sy - 8 >= clip.y0 ? sy - 8 : sy + 3;
      } else {                                // route up or down: to the right, else the left
        lx = sx + 3 + ink < clip.x1 ? sx + 3 : sx - 3 - ink;
        ly = std::min(std::max(sy - 2, clip.y0), clip.y1 - 5);
      }
      drawText(g, clip, tiny, d.planeLabel, lx, ly, st.planeC);
    }
  }
}

int Scene::missingAssets(char ids[][ASSET_ID_MAX + 1], uint32_t *hashes, int max) const {
  int n = 0;
  for (int i = 0; i < n_ && n < max; i++) {
    const Node &nd = nodes_[i];
    AssetView v;
    if (nd.type != Type::Image || assets().find(nd.assetKey, nd.assetHash, &v)) continue;
    bool dup = false;
    for (int k = 0; k < n; k++) if (!strcmp(ids[k], nd.asset)) dup = true;
    if (dup) continue;
    strncpy(ids[n], nd.asset, ASSET_ID_MAX);
    ids[n][ASSET_ID_MAX] = 0;
    hashes[n++] = nd.assetHash;
  }
  return n;
}

// Seconds to show for a countdown node: the true value, except that a 1 s rise (timing jitter) is ignored so the number never
// flickers 21 -> 22 -> 21; a bigger rise (the target genuinely moved) is shown.
int Scene::displaySecs(const Node &nd, uint32_t nowMs) const {
  int secs = countdownSecs(nd.targetEpochMs, nowMs, epochOffsetMs_);
  if (nd.shownSecs >= 0 && secs > nd.shownSecs && secs - nd.shownSecs < 2) secs = nd.shownSecs;
  if (secs != nd.shownSecs) {
    if (nd.shownSecs >= 0 && secs == nd.shownSecs - 1 && nd.lastChangeMs && nd.lastTarget == nd.targetEpochMs) {
      const uint32_t interval = nowMs - nd.lastChangeMs;
      if (interval < tickMin_) tickMin_ = interval;
      if (interval > tickMax_) tickMax_ = interval;
    }
    nd.lastChangeMs = nowMs;
    nd.lastTarget = nd.targetEpochMs;
  }
  nd.shownSecs = secs;
  return secs;
}

uint32_t Scene::signature(uint32_t nowMs) const {
  uint32_t h = 2166136261u;
  for (int i = 0; i < n_; i++) {
    const Node &nd = nodes_[i];
    const uint32_t el = nowMs - nd.startMs;
    if (nd.showTo) h = fnv(h, shown(nd, nowMs));
    if (nd.blinkOn && nd.blinkOff) h = fnv(h, (el % (nd.blinkOn + nd.blinkOff)) < nd.blinkOn);
    if (nd.vx != 0 || nd.vy != 0 || nd.xf != 0 || nd.yf != 0) h = fnv(fnv(h, (uint32_t)drift(nd.vx, el, nd.xf)), (uint32_t)drift(nd.vy, el, nd.yf));
    if (nd.type == Type::Countdown) h = fnv(h, hasEpoch_ ? (uint32_t)displaySecs(nd, nowMs) : 0xFFFFu);
    if (nd.type == Type::Globe && shown(nd, nowMs)) {
      float lin = 0;
      h = fnv(fnv(h, (uint32_t)(globeTurn(nd, nowMs, &lin) * 8192.0f)), (uint32_t)(lin * 8192.0f));
      const GlobeStyle &st = styles_[nd.globe];
      if (globe_->hasPlane && st.planeBlinkOn && st.planeBlinkOff) h = fnv(h, (el % (st.planeBlinkOn + st.planeBlinkOff)) < st.planeBlinkOn);
    }
    if ((nd.type == Type::Marquee || nd.type == Type::Text) && nd.scroll && nd.speed > 0 && nd.w > 0) {
      int tw = textWidth(fontAt(nd.font), nd.text);
      if (tw > nd.w) h = fnv(h, (uint32_t)scrollOffset(nd, tw, el, nullptr));
    }
  }
  return h;
}

bool Scene::render(GFXcanvas16 &g, uint32_t nowMs) {
  initFonts();
  uint32_t sig = signature(nowMs);
  const uint32_t ag = assets().generation();
  if (ag != lastAssetGen_) { lastAssetGen_ = ag; dirty_ = true; } // an image we were waiting for may have arrived
  if (!dirty_ && sig == lastSig_) return false;
  dirty_ = false;
  lastSig_ = sig;
  g.fillScreen(bg_);
  for (int i = 0; i < n_; i++) {
    Node nd = nodes_[i]; // a copy: velocity and countdown text are applied to it, not to the stored scene
    const uint32_t el = nowMs - nd.startMs;
    if (!shown(nd, nowMs)) continue;
    if (nd.blinkOn && nd.blinkOff && (el % (nd.blinkOn + nd.blinkOff)) >= nd.blinkOn) continue;
    const int dx = drift(nd.vx, el, nd.xf), dy = drift(nd.vy, el, nd.yf);
    nd.x += dx; nd.x2 += dx; nd.y += dy; nd.y2 += dy;
    if (nd.type == Type::Countdown) {
      const int secs = hasEpoch_ ? displaySecs(nodes_[i], nowMs) : -1;
      char buf[MAX_TEXT + 1];
      if (secs < 0) { // no server clock: show "--" in place of the number
        const char *f = nd.text; size_t o = 0;
        for (; *f && o + 3 < sizeof buf; f++) {
          if (f[0] == '{' && f[1] == 'n' && f[2] == '}') { buf[o++] = '-'; buf[o++] = '-'; f += 2; } else buf[o++] = *f;
        }
        buf[o] = 0;
      }
      else if (secs > 0) formatCountdown(nd.text, secs, buf, sizeof buf);
      else strncpy(buf, nd.asset, sizeof buf - 1), buf[sizeof buf - 1] = 0; // done_text (may be empty)
      strncpy(nd.text, buf, MAX_TEXT);
      nd.text[MAX_TEXT] = 0;
      nd.type = Type::Text;
    }
    const FontInfo &f = fontAt(nd.font);
    switch (nd.type) {
    case Type::Rect:
      if (nd.hasFill) g.fillRect(nd.x, nd.y, nd.w, nd.h, nd.fill);
      if (nd.hasBorder) g.drawRect(nd.x, nd.y, nd.w, nd.h, nd.border);
      break;
    case Type::Line:
      g.drawLine(nd.x, nd.y, nd.x2, nd.y2, nd.color);
      break;
    case Type::Dim: { // darken what is already drawn under the rect: each RGB565 channel scaled by dimK/256
      const int W = g.width(), H = g.height();
      const int x0 = nd.x < 0 ? 0 : nd.x, y0 = nd.y < 0 ? 0 : nd.y;
      const int x1 = nd.x + nd.w > W ? W : nd.x + nd.w, y1 = nd.y + nd.h > H ? H : nd.y + nd.h;
      uint16_t *buf = g.getBuffer();
      for (int y = y0; y < y1; y++)
        for (int x = x0; x < x1; x++) {
          uint16_t &c = buf[y * W + x];
          const uint32_t r = ((c >> 11) & 31) * nd.dimK >> 8, gr = ((c >> 5) & 63) * nd.dimK >> 8, b = (c & 31) * nd.dimK >> 8;
          c = (uint16_t)((r << 11) | (gr << 5) | b);
        }
      break;
    }
    case Type::Globe:
      drawGlobe(g, nodes_[i], nowMs);
      break;
    case Type::Image: {
      AssetView v;
      if (!assets().find(nd.assetKey, nd.assetHash, &v)) break; // not fetched yet: draw nothing until it arrives
      for (int j = 0; j < v.h; j++)
        for (int i = 0; i < v.w; i++) {
          uint16_t c = v.px[j * v.w + i];
          if (c) g.drawPixel(nd.x + i, nd.y + j, c);
        }
      break;
    }
    case Type::Text:
    case Type::Marquee: {
      int tw = textWidth(f, nd.text);
      Clip clip = {nd.x, nd.y, nd.w > 0 ? nd.x + nd.w : 4096, nd.y + f.lineHeight};
      const bool overflows = nd.w > 0 && tw > nd.w;
      if (overflows && nd.scroll && nd.speed > 0) {
        int period = 0;
        int off = scrollOffset(nd, tw, el, &period);
        if (nd.mode == ScrollMode::Loop) {
          int x0 = nd.leftward ? nd.x - off : nd.x - period + off;
          for (int x = x0; x < nd.x + nd.w; x += period) drawText(g, clip, f, nd.text, x, nd.y, nd.color);
        } else {
          int pos = nd.leftward ? off : (tw - nd.w) - off; // `dir: right` starts at the far end
          drawText(g, clip, f, nd.text, nd.x - pos, nd.y, nd.color);
        }
        break;
      }
      int x = nd.x;
      if (nd.w > 0 && tw < nd.w) {
        if (nd.align == Align::Right) x = nd.x + nd.w - tw;
        else if (nd.align == Align::Center) x = nd.x + (nd.w - tw) / 2;
      }
      drawText(g, clip, f, nd.text, x, nd.y, nd.color);
      break;
    }
    }
  }
  return true;
}

} // namespace scene
