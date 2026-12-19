// Native renderer: sim <input.json | pattern:N | system:SCREEN> <output.png> [tick]. Draws the layout on a 128x64
// GFXcanvas16 and writes a PNG with each LED shown as a round dot.
// sim qr <text>: prints the QR code for text, one row of 0/1 per line (the setup page draws the phone link with it).
#include <Adafruit_GFX.h>
#include <ArduinoJson.h>
#include <fstream>
#include <sstream>
#include <vector>
#define STB_IMAGE_WRITE_IMPLEMENTATION
#include "stb_image_write.h"
#include "Scene.h"
#include <string>
#include "Qr.h"
#include "SystemScreens.h"
#include "TestPatterns.h"
#if __has_include("TubeBoard.h")   // the old tube board (a private checkout's; the golden test compares scenes with it)
#include "TubeBoard.h"
#define HAVE_TUBEBOARD 1
#endif

constexpr int W = 128, H = 64, S = 6; // S = pixels per LED in the PNG

// Image nodes: load assets/lwi/<id>.lwi (found relative to this binary: sim/out/sim -> ../../assets/lwi) like the panel would
// fetch them from the server.
static std::string assetDir;
static void feedAssets(scene::Scene &sc) {
  char ids[8][scene::ASSET_ID_MAX + 1];
  uint32_t hashes[8];
  int n = sc.missingAssets(ids, hashes, 8);
  for (int i = 0; i < n; i++) {
    std::ifstream f(assetDir + ids[i] + ".lwi", std::ios::binary);
    if (!f) continue;
    std::vector<uint8_t> d((std::istreambuf_iterator<char>(f)), std::istreambuf_iterator<char>());
    scene::assets().insertLwi(scene::assetKey(ids[i]), hashes[i], d.data(), d.size());
  }
}

int main(int argc, char **argv) {
  { std::string self = argv[0]; size_t k = self.find_last_of('/'); assetDir = (k == std::string::npos ? "." : self.substr(0, k)) + "/../../assets/lwi/"; }
  if (argc == 3 && !strcmp(argv[1], "qr")) {
    static ui::Qr qr;
    if (!qr.encode(argv[2])) { fprintf(stderr, "too long for a QR code\n"); return 1; }
    for (int y = 0; y < qr.size(); y++) { for (int x = 0; x < qr.size(); x++) putchar(qr.dark(x, y) ? '1' : '0'); putchar('\n'); }
    return 0;
  }
  if (argc < 3) { fprintf(stderr, "usage: sim in.json out.png [tick]\n"); return 2; }
  GFXcanvas16 canvas(W, H);
  const uint32_t tick = argc > 3 ? atoi(argv[3]) : 0;
  if (strncmp(argv[1], "pattern:", 8) == 0) {
    ui::drawTestPattern(canvas, atoi(argv[1] + 8), tick);
  } else if (strncmp(argv[1], "system:", 7) == 0) {
    // The panel's own screens with sample details: system:<name>[:holdMs]
    static const char *names[] = {"none", "wifi", "phone", "joining", "failed", "find", "pair", "paired", "lost", "hold"};
    int k = -1;
    char name[16] = "";
    sscanf(argv[1] + 7, "%15[a-z]", name);
    for (int i = 0; i < (int)(sizeof names / sizeof *names); i++) if (!strcmp(name, names[i])) k = i;
    if (k < 1) { fprintf(stderr, "unknown screen %s\n", name); return 2; }
    ui::ScreenInfo in;
    snprintf(in.apName, sizeof in.apName, "Pixelbricks-3F9A");
    snprintf(in.ssid, sizeof in.ssid, "Home Wi-Fi");
    snprintf(in.code, sizeof in.code, "482915");
    snprintf(in.ip, sizeof in.ip, "192.168.1.73");
    const char *hold = strchr(argv[1] + 7, ':');
    in.holdMs = hold ? atoi(hold + 1) : 2300;
    JsonDocument doc;
    ui::systemScene(doc, (ui::Screen)k, in);
    static scene::Scene sc;
    const char *err = nullptr;
    if (!sc.load(doc.as<JsonObjectConst>(), 0, &err)) { fprintf(stderr, "scene error: %s\n", err); return 1; }
    sc.render(canvas, tick * 1000u / 30u);
    ui::systemOverlay(canvas, (ui::Screen)k, in);
  } else {
    std::ifstream f(argv[1]);
    std::stringstream ss; ss << f.rdbuf();
    JsonDocument doc;
    if (deserializeJson(doc, ss.str())) { fprintf(stderr, "bad json\n"); return 1; }
    if (doc["nodes"].is<JsonArray>()) {
      // Scene file: tick = frames at 30 fps since the scene was loaded.
      static scene::Scene sc;
      const char *err = nullptr;
      if (!sc.load(doc.as<JsonObjectConst>(), 0, &err)) { fprintf(stderr, "scene error: %s\n", err); return 1; }
      feedAssets(sc);
      // Optional 5th/6th args: a second scene file and the tick at which it replaces the first (continuity test).
      if (argc > 5) {
        std::ifstream f2(argv[4]);
        std::stringstream ss2; ss2 << f2.rdbuf();
        JsonDocument doc2;
        if (deserializeJson(doc2, ss2.str())) { fprintf(stderr, "bad second json\n"); return 1; }
        sc.render(canvas, 0);
        if (!sc.load(doc2.as<JsonObjectConst>(), atoi(argv[5]) * 1000u / 30u, &err)) { fprintf(stderr, "scene error: %s\n", err); return 1; }
      }
      sc.render(canvas, tick * 1000u / 30u);
    } else {
#ifdef HAVE_TUBEBOARD
      ui::drawTubeBoard(canvas, doc.as<JsonObjectConst>(), tick);
#else
      fprintf(stderr, "not a scene (no \"nodes\")\n");
      return 1;
#endif
    }
  }

  std::vector<uint8_t> img(W * S * H * S * 3, 8);
  const uint16_t *px = canvas.getBuffer();
  for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) {
    uint16_t c = px[y * W + x];
    int r = ((c >> 11) & 31) * 255 / 31, g = ((c >> 5) & 63) * 255 / 63, b = (c & 31) * 255 / 31;
    for (int dy = 0; dy < S; dy++) for (int dx = 0; dx < S; dx++) {
      float ox = dx - (S - 1) / 2.0f, oy = dy - (S - 1) / 2.0f;
      if (ox * ox + oy * oy > 6.0f) continue; // round dot, dark gap
      uint8_t *o = &img[((y * S + dy) * W * S + x * S + dx) * 3];
      o[0] = r ? r : 20; o[1] = g ? g : 20; o[2] = b ? b : 20; // unlit LEDs faintly visible
    }
  }
  stbi_write_png(argv[2], W * S, H * S, 3, img.data(), W * S * 3);
  return 0;
}
