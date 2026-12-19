// Scene renderer: parses a scene (flat list of absolutely positioned nodes, see docs/SCENE_PROTOCOL.md) and draws it
// with Adafruit_GFX. Runs unchanged in the simulator and on the panel. No heap allocation after construction.
#pragma once
#include <Adafruit_GFX.h>
#include <ArduinoJson.h>
#include "Assets.h"

namespace scene {

constexpr int MAX_NODES = 256;
constexpr int MAX_TEXT = 128;

enum class Type : uint8_t { Rect, Line, Text, Marquee, Image, Countdown, Dim, Globe };

// The `globe` node: an orthographic Earth with coastlines, two paths and markers, turning from one view centre to another
// across its show window. What it shows (paths, marks, plane: too big for a Node) is the scene's `globe` object, shared by
// all its globe nodes; each node is one way of drawing it (a style), stored in the scene's style table.
constexpr int GLOBE_PATH_MAX = 240;   // points in each path
constexpr int GLOBE_MARKS_MAX = 4;
constexpr int GLOBE_STYLES_MAX = 12;  // globe nodes per scene
struct Vec3 { float x, y, z; };
struct GlobeData {
  bool hasFrom = false, hasTo = false, hasPlane = false, aheadDotted = false;
  Vec3 from{1, 0, 0}, to{1, 0, 0};    // default view centres at the start and the end of the turn (unit vectors)
  int nFlown = 0, nAhead = 0, nMarks = 0;
  Vec3 flown[GLOBE_PATH_MAX], ahead[GLOBE_PATH_MAX], marks[GLOBE_MARKS_MAX], plane{1, 0, 0};
  char markLabel[GLOBE_MARKS_MAX][6] = {{0}};   // tiny text beside each mark (airport codes)
  char planeLabel[9] = {0};                      // tiny text beside the plane (its flight number), off the route's line
};
enum class GlobeAlign : uint8_t { North, Route, Spin, Heading };
struct GlobeStyle {
  Vec3 from{1, 0, 0}, to{1, 0, 0};    // this node's view centres (its own `from`/`to`, else the data's)
  uint16_t holdMs = 1500;             // held still this long at each end of the show window
  uint16_t ocean = 0, land = 0, coast = 0, rim = 0, flownC = 0, aheadC = 0, markC = 0, planeC = 0, gridC = 0;
  bool hasOcean = false, hasLand = false, hasRim = true, limb = false, drawOn = false, aa = false;
  GlobeAlign align = GlobeAlign::North;  // north up; route: the from->to great circle straight across; spin: north up, turning;
                                         // heading: the way towards `to` up (as seen from the plane)
  float spinDeg = 360;                // spin: how far it turns east to west across the window (about the Earth's axis)
  uint8_t coastEvery = 1;             // 2 = dotted coastline
  uint8_t gridDeg = 0;                // latitude/longitude lines every this many degrees (0 = none)
  int16_t endR = 0;                   // "w_end": radius at the two ends of the turn (zoomed in), easing to `w` in the middle; 0 = always `w`
  uint16_t planeBlinkOn = 0, planeBlinkOff = 0;
  int16_t clip[4] = {0, 0, 4096, 4096};  // drawn only inside [x0,y0,x1,y1): a globe bigger than its area is cut off there
};
enum class Align : uint8_t { Left, Center, Right };
// How text that is wider than its box scrolls: loop = continuous with a gap, bounce = to the end and back, jump = to the
// end then snap back to the start. Each pauses at the start and end for pauseMs / pauseEndMs.
enum class ScrollMode : uint8_t { Loop, Bounce, Jump };

struct Node {
  Type type = Type::Rect;
  Align align = Align::Left;
  uint8_t font = 1; // index into the font table (tiny, small, medium, large)
  bool hasFill = false, hasBorder = false, leftward = true;
  bool scroll = false; // scroll instead of clipping when the text is wider than w (always true for `marquee`)
  ScrollMode mode = ScrollMode::Bounce;
  uint16_t pauseMs = 1000, pauseEndMs = 1000; // dwell at the start / at the far end
  uint8_t passes = 0; // scrolling: times through before stopping at the start (0 = for ever)
  int16_t x = 0, y = 0, w = 0, h = 0, x2 = 0, y2 = 0, gap = 12;
  uint16_t color = 0xFFFF, fill = 0, border = 0;
  uint16_t dimK = 128; // dim: brightness kept (0..256, 256 = unchanged) for the pixels under the rect; set from `amount` (how much to darken, 0..1)
  uint16_t blinkOn = 0, blinkOff = 0; // ms; 0 = steady
  uint32_t showFrom = 0, showTo = 0;  // visible only while the scene's loop clock is in [showFrom, showTo) ms; showTo 0 = always
  uint32_t showPeriod = 0;            // `show_period_ms`: the window repeats every this many ms of the loop (0 = once per loop)
  uint8_t globe = 0;                  // globe: its index in the scene's style table
  float speed = 0;                    // px/s for marquee
  float vx = 0, vy = 0;               // px/s the whole node drifts from (x, y) since the scene's positions were computed (any node type)
  float xf = 0, yf = 0;               // sub-pixel part of the anchor (pixels, may be fractional), added before rounding
  int64_t targetEpochMs = 0;          // countdown: the moment it counts down to, in server epoch milliseconds
  char asset[ASSET_ID_MAX + 1] = {0}; // image: asset id, e.g. "logo/BAW"
  uint32_t assetKey = 0, assetHash = 0; // image: lookup key and content hash (a changed hash means refetch)
  uint32_t idHash = 0;  // hash of the node's `id`; lets animations keep their phase across scene updates
  uint32_t startMs = 0; // when this node's animation clock started
  mutable int shownSecs = -1;
  mutable uint32_t lastChangeMs = 0;  // countdown: when the displayed number last changed (for tick-interval measurement)
  mutable int64_t lastTarget = 0;     // countdown: the target at that moment (an interval only counts if the target did not move)         // countdown: the number last displayed (to ignore one-second jitter going upwards)
  char text[MAX_TEXT + 1] = {0};
};

class Scene {
public:
  // Replace the scene. Returns false and leaves the current scene untouched on an invalid document.
  // `err` (optional) receives a static message.
  bool load(JsonObjectConst root, uint32_t nowMs, const char **err = nullptr);
  // Draw at nowMs. Returns true if the canvas was redrawn (something visible changed), false if it was left alone.
  bool render(GFXcanvas16 &g, uint32_t nowMs);   // a canvas, not just a GFX: `dim` nodes read back what is already drawn
  // Force the next render() to redraw even if nothing in the scene changed (e.g. a device overlay appeared/vanished).
  void invalidate() { dirty_ = true; }
  // Shortest and longest interval between countdown ticks (ms) since the last call, counting only ticks where the target did not
  // move: pure render timing, free of any re-estimation. Returns false if there were none.
  bool takeTickStats(uint32_t *mn, uint32_t *mx) {
    const bool any = tickMax_ != 0;
    *mn = tickMin_; *mx = tickMax_;
    tickMin_ = 0xFFFFFFFFu; tickMax_ = 0;
    return any;
  }
  bool loaded() const { return loaded_; }
  int nodeCount() const { return n_; }
  int skippedCount() const { return skipped_; }
  // Image nodes whose picture is not in the cache yet: fills ids/hashes (up to max) and returns how many are missing.
  int missingAssets(char ids[][ASSET_ID_MAX + 1], uint32_t *hashes, int max) const;
  // Animations never move faster than this (px/s); see the motion budget in docs/PLAN.md.
  void setMaxMotion(float pxPerS) { maxMotion_ = pxPerS; }

private:
  // Node storage lives in PSRAM on the device (internal RAM is needed for the HUB75 DMA buffers and Wi-Fi).
  Node *nodes_ = nullptr;   // committed scene
  Node *scratch_ = nullptr; // parse target; committed by copy only when the whole document is valid
  // the scene's globe data and its globe nodes' styles; parsed into the scratch pair, swapped in with the nodes
  GlobeData *globe_ = nullptr, *globeScratch_ = nullptr;
  GlobeStyle *styles_ = nullptr, *stylesScratch_ = nullptr;
  bool allocate();
  // 0..1: how far the globe has turned from `from` to `to` (eased, after the hold); `linear` gets the plain fraction of its window
  float globeTurn(const Node &nd, uint32_t nowMs, float *linear = nullptr) const;
  void drawGlobe(GFXcanvas16 &g, const Node &nd, uint32_t nowMs) const;
  int n_ = 0, skipped_ = 0;
  bool loaded_ = false;
  uint32_t loopMs_ = 0, loopStartMs_ = 0; // scene-level `loop_ms`: the clock that `show_ms` windows are measured on, restarted by each load
  uint32_t lastSig_ = 0, lastAssetGen_ = 0;
  int64_t offSamples_[8] = {0};  // recent (server epoch - device millis) samples; each one is too small by that scene's network delay
  uint32_t offAt_[8] = {0};
  int nOff_ = 0;
  int displaySecs(const Node &nd, uint32_t nowMs) const;
  mutable uint32_t tickMin_ = 0xFFFFFFFFu, tickMax_ = 0;
  int ageMsAtLoad_ = 0;       // how old the scene's positions were when it loaded (its `built_ms` against the synced server clock)
  bool hasEpoch_ = false;     // false if the scene carried no `now_ms`: countdowns then show "--" instead of nonsense
  int64_t epochOffsetMs_ = 0; // server epoch ms minus this device's millis(), measured when the scene loaded
  uint16_t bg_ = 0;
  bool dirty_ = true;
  float maxMotion_ = 12.0f;

  uint32_t signature(uint32_t nowMs) const;
  // The loop clock as a node sees it: the scene's loop clock, folded to the node's own period if it has one.
  uint32_t nodeClock(const Node &nd, uint32_t nowMs) const {
    uint32_t t = (nowMs - loopStartMs_) % loopMs_;
    return nd.showPeriod ? t % nd.showPeriod : t;
  }
  bool shown(const Node &nd, uint32_t nowMs) const {
    if (!loopMs_ || !nd.showTo) return true;
    const uint32_t t = nodeClock(nd, nowMs);
    return t >= nd.showFrom && t < nd.showTo;
  }
};

// Font access, shared with the font-metrics dump used for layout on the Mac.
struct FontInfo {
  const char *name;
  const GFXfont *gfx; // nullptr = built-in 5x7
  int ascent;         // pixels from top of the line box to the baseline
  int lineHeight;
};
int fontCount();
const FontInfo &fontAt(int index);
int fontIndexByName(const char *name); // -1 if unknown
int textWidth(const FontInfo &f, const char *s);
// Pixels from a glyph's origin to its first lit column (so left-aligned text can line up by its ink, not its advance box).
int leftBearing(const FontInfo &f, uint8_t c);

} // namespace scene
