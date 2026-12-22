#include "SystemScreens.h"
#include <stdio.h>
#include <string.h>
#include "Qr.h"

namespace ui {

static const char *AMBER = "#ff9600", *WHITE = "#e6e6e6", *DIM = "#8c8c8c";
constexpr int QR_SCALE = 2, QR_QUIET = 2;   // 2 x 2 LEDs per module, a 2-module light border

static void line(JsonArray nodes, const char *id, int x, int y, int w, const char *text, const char *color,
                 const char *font = "small", bool center = false) {
  JsonObject n = nodes.add<JsonObject>();
  n["id"] = id;
  n["type"] = "text";
  n["x"] = x;
  n["y"] = y;
  n["w"] = w;
  n["font"] = font;
  n["text"] = text;
  n["color"] = color;
  if (center) n["align"] = "center";
  n["overflow"] = "scroll";     // too long (a network name): bounce, never clip
  n["mode"] = "bounce";
  n["speed_px_s"] = 12;
  n["pause_ms"] = 1500;
}

static void centred(JsonArray nodes, const char *id, int y, const char *text, const char *color, const char *font = "small") {
  line(nodes, id, 2, y, 124, text, color, font, true);
}

static void wifiQrText(char *out, size_t n, const char *apName) {
  snprintf(out, n, "WIFI:S:%s;;", apName);   // the open setup network (no T: field means no password; keeps the code small)
}

void systemScene(JsonDocument &doc, Screen s, const ScreenInfo &in) {
  doc.clear();
  doc["v"] = 1;
  doc["bg"] = "#000000";
  JsonArray nodes = doc["nodes"].to<JsonArray>();
  char buf[48];
  switch (s) {
    case Screen::None:
      break;
    case Screen::WifiSetup: {   // the QR code takes the left 60 px (systemOverlay); the text starts just after it
      line(nodes, "t", 62, 4, 66, "Join Wi-Fi", AMBER);
      // "Pixelbricks-3F9A" is too wide for one line: break it before the dash
      const char *dash = strchr(in.apName, '-');
      if (dash) {
        snprintf(buf, sizeof buf, "%.*s", (int)(dash - in.apName), in.apName);
        line(nodes, "ap", 62, 16, 66, buf, WHITE);
        line(nodes, "ap2", 62, 26, 66, dash, WHITE);
      } else {
        line(nodes, "ap", 62, 16, 66, in.apName, WHITE);
      }
      line(nodes, "a", 62, 40, 66, "to set up", DIM);
      line(nodes, "b", 62, 50, 66, "the panel", DIM);
      break;
    }
    case Screen::PhoneJoined:
      centred(nodes, "t", 10, "Phone connected", AMBER);
      centred(nodes, "a", 24, "Sign in to Wi-Fi", WHITE);
      centred(nodes, "b", 34, "on your phone", WHITE);
      centred(nodes, "d", 56, "(or open 192.168.4.1)", DIM, "tiny");
      break;
    case Screen::Joining:
      centred(nodes, "t", 18, "Joining", AMBER);
      centred(nodes, "s", 32, in.ssid, WHITE);
      break;
    case Screen::JoinFailed:
      centred(nodes, "t", 10, "Couldn't join", AMBER);
      centred(nodes, "s", 22, in.ssid, WHITE);
      centred(nodes, "a", 40, "Check the password", DIM);
      centred(nodes, "b", 50, "and try again", DIM);
      break;
    case Screen::FindServer:    // the QR code (the setup steps) takes the left 62 px (systemOverlay)
      line(nodes, "t", 64, 3, 62, "No server", AMBER);
      line(nodes, "a", 64, 17, 62, "Run the server", WHITE, "tiny");
      line(nodes, "b", 64, 25, 62, "on a Mac on", WHITE, "tiny");
      line(nodes, "c", 64, 33, 62, "this Wi-Fi.", WHITE, "tiny");
      line(nodes, "d", 64, 45, 62, "Scan for steps", DIM, "tiny");
      line(nodes, "ip", 64, 56, 62, in.ip, DIM, "tiny");
      break;
    case Screen::Pair: {
      centred(nodes, "t", 2, "Pair this panel", AMBER);
      snprintf(buf, sizeof buf, "%.3s %.3s", in.code, in.code + 3);
      centred(nodes, "code", 16, buf, WHITE, "large");
      centred(nodes, "a", 44, "Enter the code on", DIM);
      centred(nodes, "b", 54, "the setup page", DIM);
      break;
    }
    case Screen::Paired:
      centred(nodes, "t", 22, "Paired", AMBER, "medium");
      break;
    case Screen::ServerLost:
      if (!in.code[0]) {                         // the first few minutes: it may just be restarting
        centred(nodes, "t", 14, "Can't find server", AMBER);
        centred(nodes, "a", 30, "Is it on?", WHITE);
        break;
      }
      centred(nodes, "t", 2, "Can't find server", AMBER);
      centred(nodes, "a", 13, "or pair a new one:", WHITE);
      snprintf(buf, sizeof buf, "%.3s %.3s", in.code, in.code + 3);
      centred(nodes, "code", 24, buf, WHITE, "large");
      centred(nodes, "b", 55, "Enter it on its Setup page", DIM, "tiny");
      break;
    case Screen::HoldBoot: {
      const int ms = in.holdMs;
      if (ms < HOLD_FORGET_SERVER_MS) {
        centred(nodes, "t", 14, "Keep holding", AMBER);
        snprintf(buf, sizeof buf, "Forget server in %d", (HOLD_FORGET_SERVER_MS - ms + 999) / 1000);
        centred(nodes, "a", 30, buf, WHITE);
      } else if (ms < HOLD_FORGET_WIFI_MS) {
        centred(nodes, "t", 6, "Release to", AMBER);
        centred(nodes, "u", 16, "forget the server", AMBER);
        centred(nodes, "a", 34, "Keep holding to", DIM);
        snprintf(buf, sizeof buf, "forget Wi-Fi too  %d", (HOLD_FORGET_WIFI_MS - ms + 999) / 1000);
        centred(nodes, "b", 44, buf, DIM);
      } else {
        centred(nodes, "t", 14, "Release to forget", AMBER);
        centred(nodes, "u", 24, "server and Wi-Fi", AMBER);
      }
      break;
    }
  }
}

void systemOverlay(Adafruit_GFX &g, Screen s, const ScreenInfo &in) {
  if (s != Screen::WifiSetup && s != Screen::FindServer) return;
  static Qr qr;   // ~0.8 KB: kept out of the caller's stack
  char text[64];
  if (s == Screen::WifiSetup) wifiQrText(text, sizeof text, in.apName);
  else snprintf(text, sizeof text, "%s", SETUP_URL);
  if (!qr.encode(text)) return;
  // the longer setup address makes a bigger code: a thinner light border keeps it inside the 64 rows and clear of the text
  const int quiet = qr.size() > 25 ? 1 : QR_QUIET, side = (qr.size() + 2 * quiet) * QR_SCALE;
  qr.draw(g, quiet == 1 ? 0 : 2, (64 - side) / 2 & ~1, QR_SCALE, 0x0000, 0xFFFF, quiet);
}

} // namespace ui
