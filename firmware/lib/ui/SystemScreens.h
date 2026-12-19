// The panel's own screens, for when there is no server to draw anything: Wi-Fi setup, finding the server, pairing, and
// the BOOT button's re-pair countdown. Each is an ordinary scene (drawn by the same renderer as everything else), plus a QR
// code drawn on top for the Wi-Fi setup screen. Shared with the simulator (sim/sim.cpp `system:<screen>`) for checking.
#pragma once
#include <Adafruit_GFX.h>
#include <ArduinoJson.h>

namespace ui {

enum class Screen : uint8_t {
  None,          // the server's scene
  WifiSetup,     // the setup network is open: join it (QR code)
  PhoneJoined,   // a phone is on the setup network: choose the home Wi-Fi there
  Joining,       // trying the Wi-Fi just entered
  JoinFailed,    // it did not connect
  FindServer,    // on Wi-Fi, looking for a server (mDNS): a QR code to the setup steps
  Pair,          // a server was found and this panel is not paired: show the code
  Paired,        // pairing just worked
  ServerLost,    // paired, but its server has not been found for a while: a code to pair with another Mac
  HoldBoot,      // the BOOT button is being held: forgetting the server (and Wi-Fi) on release
};

struct ScreenInfo {
  char apName[24] = "";   // setup network, "Pixelbricks-AB12"
  char ssid[33] = "";     // the home network being joined
  char code[8] = "";      // pairing code, 6 digits
  char ip[16] = "";       // this panel's address on the home network
  int holdMs = 0;         // HoldBoot: how long the button has been held
};

// Where "No Mac yet" sends people (its QR code). Upper case so it fits the smallest code: GitHub ignores case in names.
// An override must stay upper case (A-Z, 0-9, " $%*+-./:") and short (up to 47 characters): anything else needs a
// bigger code, taller than the panel.
#ifndef PIXELBRICKS_SETUP_URL
#define PIXELBRICKS_SETUP_URL "HTTPS://GITHUB.COM/ASTREET/PIXELBRICKS"
#endif
constexpr const char *SETUP_URL = PIXELBRICKS_SETUP_URL;

constexpr int HOLD_FORGET_SERVER_MS = 5000;   // release after this: forget the server (pair again)
constexpr int HOLD_FORGET_WIFI_MS = 10000;    // release after this: forget the Wi-Fi too

// Fills doc with the scene for this screen.
void systemScene(JsonDocument &doc, Screen s, const ScreenInfo &info);
// Draws what a scene cannot (the QR code) over the rendered scene.
void systemOverlay(Adafruit_GFX &g, Screen s, const ScreenInfo &info);

} // namespace ui
