// Panel app: connects to Wi-Fi, receives scenes pushed by the Mac over a live stream (Server-Sent Events), and renders them
// locally. The stream is the only way scenes arrive: the newest one received is the one shown. A separate slow request only
// reports the panel's health.
// All data logic and layout live on the Mac (server/); the device only draws primitives and runs local animations.
#include <Arduino.h>
#include <ArduinoJson.h>
#include <HTTPClient.h>
#include <Preferences.h>
#include <Update.h>
#include <WiFi.h>
#include <esp_heap_caps.h>
#include <esp_system.h>
#include "Icons.h"
#include "Scene.h"
#include "SystemScreens.h"
#include "net.h"
#include "panel.h"
#include "mbedtls/pk.h"
#include "mbedtls/sha256.h"
#include <esp_ota_ops.h>

static Panel *panel;
static PanelSettings settings;
static volatile uint32_t fetchOk = 0, fetchFail = 0; // reported to the server for the Device tab
static scene::Scene sceneState;

// Images the current scene needs that are not cached yet; the fetch task downloads them (see fetchAssets()).
struct AssetReq { char id[scene::ASSET_ID_MAX + 1]; uint32_t hash; };
static AssetReq assetQueue[8];
static int assetQueued = 0;

// The fetch task parses into `pending`; the render loop picks it up. Both only touch `pending` under the mutex.
static SemaphoreHandle_t pendingMutex;
static JsonDocument pending;
static volatile bool pendingReady = false;
static volatile uint32_t lastOkMs = 0; // millis() of the last data from the server on the stream, 0 = never

static volatile bool streamUp = false;     // true while the live stream connection is open
static TaskHandle_t assetTaskHandle = nullptr;       // woken as soon as the scene lists an image we do not have
static volatile uint32_t offerMs = 0, sceneLoads = 0; // when the newest scene arrived (for the scene-to-screen latency) and how many were shown
static volatile uint32_t loadMsLast = 0, showMsLast = 0, latMsLast = 0, tickMinLast = 0, tickMaxLast = 0;
// drawing: the slowest scene render, and frames that overran FRAME_MS, since the last telemetry report (which resets them)
static volatile uint32_t renderMsMax = 0, framesLate = 0, framesAll = 0;
constexpr uint32_t FETCH_MS = 5000;
constexpr uint32_t FRAME_MS = 33;          // 30 fps loop
constexpr uint32_t OFFLINE_AFTER_MS = 60000; // no success for this long => the device draws its own offline icon
constexpr float MAX_MOTION_PX_S = 12.0f;   // motion budget at the default 144 Hz refresh (docs/PLAN.md)

// The paired server's base URL ("http://host:port"); false while there is none (see net.h).
static bool serverBase(String *base) {
  char host[40];
  uint16_t port;
  if (!net::server(host, sizeof host, &port)) return false;
  *base = String("http://") + host + ":" + port;
  return true;
}

// Download one queued image ("LWI1" blob, see lib/scene/Assets.h) into the cache. Runs in the fetch task.
static void fetchAssets() {
  for (;;) {
    AssetReq r;
    xSemaphoreTake(pendingMutex, portMAX_DELAY);
    if (!assetQueued) { xSemaphoreGive(pendingMutex); return; }
    r = assetQueue[0];
    for (int i = 1; i < assetQueued; i++) assetQueue[i - 1] = assetQueue[i];
    assetQueued--;
    xSemaphoreGive(pendingMutex);
    String base;
    if (!serverBase(&base)) return;
    HTTPClient http;
    http.setTimeout(8000);
    char hex[12];
    snprintf(hex, sizeof hex, "%x", (unsigned)r.hash);
    http.begin(base + "/asset/" + r.id + "?h=" + hex);
    if (http.GET() == 200) {
      int len = http.getSize();
      if (len > 8 && len <= 8 + scene::ASSET_MAX_W * scene::ASSET_MAX_H * 2) {
        uint8_t *buf = (uint8_t *)heap_caps_malloc(len, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
        if (!buf) buf = (uint8_t *)malloc(len);
        if (buf) {
          WiFiClient *st = http.getStreamPtr();
          int got = 0;
          uint32_t t0 = millis();
          while (got < len && millis() - t0 < 6000) {
            int n = st->readBytes(buf + got, len - got);
            if (n > 0) got += n; else delay(5);
          }
          if (got == len) scene::assets().insertLwi(scene::assetKey(r.id), r.hash, buf, len);
          free(buf);
        }
      }
    }
    http.end();
  }
}

// Hand a freshly parsed scene to the render loop. The stream delivers scenes in order, so the newest one received is the one to show.
static void offerScene(JsonDocument &fresh) {
  lastOkMs = millis() ? millis() : 1;
  offerMs = millis();
  xSemaphoreTake(pendingMutex, portMAX_DELAY);
  pending = fresh;
  pendingReady = true;
  xSemaphoreGive(pendingMutex);
}

// The live stream: one long-lived HTTP connection; the server writes "data: {scene}" whenever the picture changes and a
// ":keepalive" comment every 10 s. Reconnects on any problem.
static void streamTask(void *) {
  const size_t CAP = 32768;
  char *acc = (char *)heap_caps_malloc(CAP, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
  if (!acc) acc = (char *)malloc(CAP / 2);
  for (;;) {
    char host[40];
    uint16_t port;
    if (!net::server(host, sizeof host, &port)) { vTaskDelay(pdMS_TO_TICKS(1000)); continue; }
    WiFiClient c;
    if (!c.connect(host, port, 5000)) {
      Serial.println("stream: connect failed");
      net::serverFailed();
      vTaskDelay(pdMS_TO_TICKS(3000));
      continue;
    }
    c.setNoDelay(true);
    c.printf("GET /stream?up=%lu&id=%s HTTP/1.1\r\nHost: %s\r\nAccept: text/event-stream\r\nConnection: close\r\n\r\n",
             (unsigned long)(millis() / 1000), net::panelId(), host);
    // Read without ever blocking: take whatever has arrived, split it into lines, and sleep when there is nothing. (A blocking
    // read on a quiet stream spins at task priority and starves the idle task, which trips the watchdog.)
    size_t len = 0;
    bool headersDone = false, statusOk = false, firstLine = true;
    uint32_t lastRx = millis();
    while (c.connected() || c.available()) {
      int avail = c.available();
      if (avail <= 0) {
        if (millis() - lastRx > 20000) break; // not even a keepalive for 20 s: the connection is dead
        vTaskDelay(pdMS_TO_TICKS(10));
        continue;
      }
      int r = c.read((uint8_t *)acc + len, (CAP - 1 - len) < (size_t)avail ? (CAP - 1 - len) : (size_t)avail);
      if (r <= 0) { vTaskDelay(pdMS_TO_TICKS(5)); continue; }
      len += r;
      lastRx = millis();
      lastOkMs = lastRx ? lastRx : 1;
      net::serverOk();                            // data on the stream counts as its Mac answering (net.cpp's lost check)
      size_t start = 0;
      for (size_t i = 0; i < len; i++) {
        if (acc[i] != '\n') continue;
        size_t end = i;
        if (end > start && acc[end - 1] == '\r') end--;
        acc[end] = 0;
        char *ln = acc + start;
        if (!headersDone) {
          if (firstLine) { statusOk = !strncmp(ln, "HTTP/1.1 200", 12) || !strncmp(ln, "HTTP/1.0 200", 12); firstLine = false; }
          else if (*ln == 0) { headersDone = true; if (statusOk) { streamUp = true; net::serverOk(); Serial.println("stream: connected"); } }
        } else if (!strncmp(ln, "data:", 5)) {
          JsonDocument fresh;
          if (!deserializeJson(fresh, ln + 5) && fresh["nodes"].is<JsonArray>()) offerScene(fresh);
        } // "event:" lines and ":keepalive" comments need no action
        start = i + 1;
      }
      if (!headersDone && !statusOk && !firstLine) break; // not a 200
      if (start > 0) { memmove(acc, acc + start, len - start); len -= start; }
      if (len >= CAP - 1) len = 0; // a line longer than the buffer: drop it rather than wedge
    }
    if (streamUp) Serial.printf("stream: closed (%lu ms since last data)\n", (unsigned long)(millis() - lastRx));
    streamUp = false;
    c.stop();
    vTaskDelay(pdMS_TO_TICKS(1000));
  }
}

static void assetTask(void *) {
  for (;;) {
    ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(2000)); // woken on demand; the timeout retries anything that failed
    fetchAssets();
  }
}

// ---- firmware updates over Wi-Fi (server/firmware.py) ------------------------------------------------------------------
// The health report carries the MD5 of the running firmware; when the Mac has published a different build, the reply names
// it. The new build is written to the spare app partition and only made the boot partition if its ECDSA P-256 signature
// verifies against the paired server's public key (learnt when pairing, net.h), so nothing else on the network can install
// firmware here.
static String runningMd5;
static uint32_t otaRetryAtMs = 0;
constexpr uint32_t OTA_RETRY_MS = 10 * 60 * 1000;   // after a failed or refused download

static bool otaSignatureOk(const uint8_t hash[32], const uint8_t *sig, size_t sigLen) {
  static char pem[256];
  if (!net::pubkey(pem, sizeof pem)) return false;
  mbedtls_pk_context pk;
  mbedtls_pk_init(&pk);
  bool ok = mbedtls_pk_parse_public_key(&pk, (const unsigned char *)pem, strlen(pem) + 1) == 0 &&
            mbedtls_pk_verify(&pk, MBEDTLS_MD_SHA256, hash, 32, sig, sigLen) == 0;
  mbedtls_pk_free(&pk);
  return ok;
}

static void otaUpdate(const String &target) {
  if (otaRetryAtMs && (int32_t)(millis() - otaRetryAtMs) < 0) return;
  Preferences prefs;
  prefs.begin("ota", false);
  bool skip = prefs.getString("skip", "") == target;   // installed once already but did not come back as this build
  prefs.end();
  if (skip) return;
  otaRetryAtMs = millis() + OTA_RETRY_MS;              // cleared by the restart on success
  String base;
  if (!serverBase(&base)) return;
  uint8_t sig[80];
  size_t sigLen = 0;
  {
    HTTPClient http;
    http.begin(base + "/firmware.sig");
    if (http.GET() != 200) { http.end(); Serial.println("ota: no signature"); return; }
    WiFiClient *st = http.getStreamPtr();
    int len = http.getSize();
    if (len <= 0 || len > (int)sizeof(sig)) { http.end(); Serial.println("ota: bad signature size"); return; }
    uint32_t t0 = millis();
    while ((int)sigLen < len && millis() - t0 < 5000) {
      int n = st->read(sig + sigLen, len - sigLen);
      if (n > 0) sigLen += n; else delay(5);
    }
    http.end();
    if ((int)sigLen != len) { Serial.println("ota: signature cut short"); return; }
  }
  HTTPClient http;
  http.begin(base + "/firmware.bin");
  if (http.GET() != 200) { http.end(); Serial.println("ota: download failed"); return; }
  int len = http.getSize();
  if (len <= 0 || !Update.begin(len)) { http.end(); Serial.printf("ota: cannot start (%d bytes)\n", len); return; }
  Update.setMD5(target.c_str());
  Serial.printf("ota: downloading %d bytes\n", len);
  mbedtls_sha256_context sha;
  mbedtls_sha256_init(&sha);
  mbedtls_sha256_starts(&sha, 0);
  static uint8_t buf[4096];
  WiFiClient *st = http.getStreamPtr();
  int got = 0;
  uint32_t lastRx = millis();
  while (got < len && millis() - lastRx < 15000) {
    int n = st->read(buf, min((int)sizeof(buf), len - got));
    if (n <= 0) { delay(2); continue; }
    lastRx = millis();
    mbedtls_sha256_update(&sha, buf, n);
    if (Update.write(buf, n) != (size_t)n) break;
    got += n;
  }
  http.end();
  uint8_t hash[32];
  mbedtls_sha256_finish(&sha, hash);
  mbedtls_sha256_free(&sha);
  if (got != len) { Update.abort(); Serial.printf("ota: download cut short (%d of %d)\n", got, len); return; }
  if (!otaSignatureOk(hash, sig, sigLen)) { Update.abort(); Serial.println("ota: SIGNATURE DOES NOT VERIFY, not installed"); return; }
  if (!Update.end()) { Serial.printf("ota: not installed (%s)\n", Update.errorString()); return; }
  prefs.begin("ota", false);
  prefs.putString("tried", target);                    // checked at the next boot (otaBootCheck)
  prefs.end();
  Serial.println("ota: installed, restarting");
  delay(200);
  ESP.restart();
}

// Rollback. A build installed over Wi-Fi starts on probation (kept in NVS, so it does not depend on the bootloader): it
// is kept once it has reached its server (the first answered health report). It goes back to the previous build (the
// other app slot) if it cannot reach the server within OTA_PROVE_MS, or if it starts OTA_PROVE_BOOTS times without
// doing so (a crash at start-up). The build that failed is then never taken again ("skip"), so the panel cannot keep
// reinstalling it. A build flashed over USB is not on probation.
bool verifyRollbackLater() { return true; }   // the Arduino core's hook: we decide below, not at start-up
static volatile bool otaOnProbation = false;
constexpr uint32_t OTA_PROVE_MS = 5 * 60 * 1000;
constexpr int OTA_PROVE_BOOTS = 3;

static void otaGoBack(const char *why) {
  Serial.printf("ota: %s, going back to the previous build\n", why);
  Preferences prefs;
  prefs.begin("ota", false);
  prefs.putString("skip", runningMd5);
  prefs.remove("prob");
  prefs.end();
  const esp_partition_t *prev = esp_ota_get_next_update_partition(nullptr);   // the other slot: the build before this one
  delay(100);
  esp_ota_mark_app_invalid_rollback_and_reboot();   // returns only if the bootloader cannot roll back itself
  if (prev && esp_ota_set_boot_partition(prev) == ESP_OK) esp_restart();
  Serial.println("ota: cannot go back");
}

static void otaProven() {
  if (!otaOnProbation) return;
  otaOnProbation = false;
  esp_ota_mark_app_valid_cancel_rollback();
  Preferences prefs;
  prefs.begin("ota", false);
  prefs.remove("prob");
  prefs.end();
  Serial.println("ota: new build reached its server, kept");
}

static void otaGuardTask(void *) {   // on its own, so a hang elsewhere cannot stop it
  while (otaOnProbation) {
    if (millis() > OTA_PROVE_MS) otaGoBack("new build never reached its server");
    vTaskDelay(pdMS_TO_TICKS(1000));
  }
  vTaskDelete(nullptr);
}

// At start-up, first thing. After an update: if the board is not running the build it installed (or the MD5s are
// computed differently), never take that build again, so a mismatch cannot turn into an update loop. If it is, the
// build is on probation until it reaches its server.
static void otaBootCheck() {
  runningMd5 = ESP.getSketchMD5();
  Preferences prefs;
  prefs.begin("ota", false);
  String tried = prefs.getString("tried", "");
  if (tried.length()) {
    if (tried != runningMd5) { prefs.putString("skip", tried); Serial.println("ota: went back from the last update"); }
    else { prefs.putString("prob", tried); prefs.putInt("boots", 0); }
    prefs.remove("tried");
  }
  String prob = prefs.getString("prob", "");
  int boots = prefs.getInt("boots", 0) + 1;
  if (prob.length() && prob == runningMd5) prefs.putInt("boots", boots);
  else if (prob.length()) prefs.remove("prob");
  prefs.end();
  if (prob.length() && prob == runningMd5) {
    otaOnProbation = true;
    Serial.printf("ota: new build on probation (start %d)\n", boots);
    if (boots > OTA_PROVE_BOOTS) otaGoBack("new build keeps restarting");
    xTaskCreatePinnedToCore(otaGuardTask, "otaguard", 3072, nullptr, 2, nullptr, 0);
  }
}

// A command from the paired server (its Setup page), carried on the answer to a health report.
static void runCommand(const String &cmd) {
  if (!cmd.length()) return;
  Serial.printf("command: %s\n", cmd.c_str());
  if (cmd == "restart") { delay(100); ESP.restart(); }
  else if (cmd == "forget_server") net::forget(false);
  else if (cmd == "forget_wifi") net::forget(true);
}

// Health report: a small request every 5 s that carries the panel's stats; the server answers 204 and shows them on the Device tab.
// It never carries a scene.
static void telemetryTask(void *) {
  static WiFiClient pipe;   // one persistent connection (the server speaks keep-alive)
  static HTTPClient http;
  http.setReuse(true);
  for (;;) {
    String base;
    static String lastBase;
    if (serverBase(&base)) {
      if (base != lastBase) { pipe.stop(); lastBase = base; }   // the server moved: do not reuse the old connection
      http.setTimeout(8000);
      String fw = String(__DATE__) + "-" + String(__TIME__);
      fw.replace(" ", "-");
      String url = base + "/telemetry?id=" + net::panelId() + "&up=" + String(millis() / 1000) +
                   "&rssi=" + String(WiFi.RSSI()) + "&heap=" + String(ESP.getFreeHeap()) +
                   "&hmax=" + String((unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL)) +
                   "&psram=" + String(ESP.getFreePsram()) + "&sv=" + String(sceneLoads) +
                   "&ok=" + String(fetchOk) + "&fail=" + String(fetchFail) + "&rst=" + String((int)esp_reset_reason()) +
                   "&br=" + String(settings.brightness) + "&brmax=" + String(MAX_BRIGHTNESS) +
                   "&hz=" + String(settings.minRefreshHz) + "&st=" + String(streamUp ? 1 : 0) + "&tmin=" + String(tickMinLast) + "&tmax=" + String(tickMaxLast) + "&ld=" + String(loadMsLast) + "&sh=" + String(showMsLast) + "&lat=" + String(latMsLast) + "&rd=" + String(renderMsMax) + "&late=" + String(framesLate) + "&frames=" + String(framesAll) + "&fw=" + fw + "&md5=" + runningMd5;
      renderMsMax = 0; framesLate = 0; framesAll = 0;
      http.begin(pipe, url);
      int code = http.GET();
      String target, cmd;
      if (code == 204 || code == 200) { fetchOk = fetchOk + 1; net::serverOk(); otaProven(); } else { fetchFail = fetchFail + 1; net::serverFailed(); }
      if (code == 200) {                                   // {"md5": "..."}: a different build is published; {"cmd": "..."}
        JsonDocument d;
        if (!deserializeJson(d, http.getString())) { target = d["md5"] | ""; cmd = d["cmd"] | ""; }
      }
      http.end();
      runCommand(cmd);
      if (target.length() == 32 && target != runningMd5) otaUpdate(target);
    }
    vTaskDelay(pdMS_TO_TICKS(FETCH_MS));
  }
}

void setup() {
  Serial.begin(115200);
  Serial.setTxTimeoutMs(0); // never block on the USB serial port: with no terminal open its buffer fills and a write would stall the loop
  otaBootCheck();           // first: a new build that crashes later in start-up still counts its starts
  panel = new Panel();
  settings = loadSettings();
  if (!panel->begin(settings)) {
    while (true) {
      Serial.println("HUB75 DMA buffer allocation failed");
      delay(2000);
    }
  }
  sceneState.setMaxMotion(MAX_MOTION_PX_S);
  net::begin();
  pendingMutex = xSemaphoreCreateMutex();
#ifndef OTA_TEST_NEVER_REPORTS   // test only: a build that never reaches its server, to check it is rolled back
  xTaskCreatePinnedToCore(telemetryTask, "telemetry", 16384, nullptr, 1, nullptr, 0);
#endif
  xTaskCreatePinnedToCore(streamTask, "stream", 12288, nullptr, 1, nullptr, 0);
  xTaskCreatePinnedToCore(assetTask, "assets", 8192, nullptr, 1, &assetTaskHandle, 0);
}

// The panel's own screens (setup, pairing, the BOOT button): drawn instead of the server's scene while net.h asks for one.
// Returns true if it drew this frame's picture.
static bool connectingShown = false;
static bool drawSystemScreen(uint32_t frameStart) {
  static ui::ScreenInfo info, last;
  static ui::Screen lastScreen = ui::Screen::None;
  static scene::Scene *sys = nullptr;
  const ui::Screen s = net::screen(&info, sceneState.loaded());
  if (s == ui::Screen::None) {
    if (lastScreen != ui::Screen::None) { sceneState.invalidate(); connectingShown = false; }   // back to the scene: redraw it
    lastScreen = s;
    return false;
  }
  if (!sys) { sys = new scene::Scene(); sys->setMaxMotion(MAX_MOTION_PX_S); }
  if (s != lastScreen || memcmp(&info, &last, sizeof info)) {
    JsonDocument doc;
    ui::systemScene(doc, s, info);
    sys->load(doc.as<JsonObjectConst>(), frameStart);
    sys->invalidate();
    last = info;
    lastScreen = s;
  }
  if (sys->render(*panel, frameStart)) {
    ui::systemOverlay(*panel, s, info);
    panel->beginFrame();
    panel->show();
  }
  return true;
}

void loop() {
  const uint32_t frameStart = millis();
  net::buttonPoll();
  if (drawSystemScreen(frameStart)) {
    while (millis() - frameStart < FRAME_MS) delay(1);
    return;
  }

  static bool checkAssetsNow = false, latencyPending = false;
  if (pendingReady) {
    xSemaphoreTake(pendingMutex, portMAX_DELAY);
    const char *err = nullptr;
    const uint32_t loadStart = millis();
    if (!sceneState.load(pending.as<JsonObjectConst>(), frameStart, &err)) Serial.printf("scene rejected: %s\n", err);
    else {
      loadMsLast = millis() - loadStart;
      checkAssetsNow = true; // look for missing images straight away, not at the next 2 s check
      sceneLoads = sceneLoads + 1;
      latencyPending = true;
      if (Serial.availableForWrite() > 96) // never wait on the USB port: with nobody reading, a blocked print stalls the draw loop
        Serial.printf("scene #%u: %d nodes (%d skipped)\n", (unsigned)sceneLoads, sceneState.nodeCount(), sceneState.skippedCount());
    }
    pending.clear();
    pendingReady = false;
    xSemaphoreGive(pendingMutex);
  }

  // Ask the fetch task for any images the scene references that we do not have (retried every 2 s until they arrive).
  static uint32_t lastAssetCheck = 0;
  if (sceneState.loaded() && (checkAssetsNow || frameStart - lastAssetCheck > 2000)) {
    lastAssetCheck = frameStart;
    checkAssetsNow = false;
    char ids[8][scene::ASSET_ID_MAX + 1];
    uint32_t hashes[8];
    int n = sceneState.missingAssets(ids, hashes, 8);
    xSemaphoreTake(pendingMutex, portMAX_DELAY);
    for (int i = 0; i < n && assetQueued < 8; i++) {
      bool queued = false;
      for (int k = 0; k < assetQueued; k++) if (!strcmp(assetQueue[k].id, ids[i])) queued = true;
      if (queued) continue;
      strncpy(assetQueue[assetQueued].id, ids[i], scene::ASSET_ID_MAX);
      assetQueue[assetQueued].id[scene::ASSET_ID_MAX] = 0;
      assetQueue[assetQueued++].hash = hashes[i];
    }
    const bool wake = assetQueued > 0;
    xSemaphoreGive(pendingMutex);
    if (wake && assetTaskHandle) xTaskNotifyGive(assetTaskHandle); // the asset task downloads now
  }

  static bool lastOffline = true;
  const uint32_t ok = lastOkMs;
  // Signed difference: the stream task can stamp lastOkMs after frameStart was taken, and an unsigned subtraction would then wrap
  // to a huge number and flash the offline icon for one frame.
  const bool offline = !ok || (int32_t)(frameStart - ok) > (int32_t)OFFLINE_AFTER_MS;
  bool drew = false;
  if (sceneState.loaded()) {
    if (offline != lastOffline) sceneState.invalidate(); // redraw the scene so the icon appears or disappears
    const uint32_t r0 = millis();
    drew = sceneState.render(*panel, frameStart);
    const uint32_t rd = millis() - r0;
    if (rd > renderMsMax) renderMsMax = rd;
    if (drew && offline) ui::drawOfflineIcon(*panel, 118, 2); // top right corner, 2 px in
  } else {
    if (!connectingShown) {
      panel->fillScreen(0);
      int16_t bx, by; uint16_t bw, bh;
      panel->getTextBounds("Connecting...", 0, 0, &bx, &by, &bw, &bh);
      panel->setCursor(((panel->width() - (int)bw) / 2 - bx) & ~1, ((panel->height() - (int)bh) / 2 - by) & ~1); // centred, on the 2 px grid
      panel->print("Connecting...");
      ui::drawOfflineIcon(*panel, 118, 2);
      drew = connectingShown = true;
    }
  }
  lastOffline = offline;
  { uint32_t mn, mx; if (sceneState.takeTickStats(&mn, &mx)) { tickMinLast = mn; tickMaxLast = mx; } } // countdown tick timing, for the Device tab
  if (drew) {
    const uint32_t t = millis();
    panel->beginFrame(); // never write into the buffer still being scanned out
    panel->show();
    showMsLast = millis() - t;
    if (latencyPending && offerMs) { latMsLast = millis() - offerMs; offerMs = 0; latencyPending = false; } // scene arrived -> on the panel
  }
  framesAll = framesAll + 1;
  if (millis() - frameStart > FRAME_MS) framesLate = framesLate + 1;
  while (millis() - frameStart < FRAME_MS) delay(1);
}
