#include "net.h"
#include <ArduinoJson.h>
#include <DNSServer.h>
#include <ESPmDNS.h>
#include <HTTPClient.h>
#include <Preferences.h>
#include <WebServer.h>
#include <WiFi.h>
#include "mbedtls/md.h"
#include "mbedtls/pk.h"
#include "mbedtls/sha256.h"
#if __has_include("secrets.h")
#include "secrets.h"        // optional starting Wi-Fi and server address (copied into NVS once)
#endif
#if __has_include("ota_pubkey.h")
#include "ota_pubkey.h"     // optional starting server key (copied into NVS once)
#endif

namespace net {

constexpr uint32_t PORTAL_AFTER_MS = 60000;    // no Wi-Fi for this long: open the setup network
constexpr uint32_t PORTAL_RETRY_MS = 60000;    // while it is open and no phone is on it, retry the saved Wi-Fi this often
constexpr uint32_t JOIN_TIMEOUT_MS = 20000;    // a network entered on the setup page must connect within this
constexpr uint32_t FAILED_SHOW_MS = 8000;      // "Couldn't join" stays up this long
constexpr uint32_t DISCOVER_EVERY_MS = 10000;  // mDNS query interval while looking
constexpr uint32_t PAIR_POLL_MS = 2000;
constexpr uint32_t PAIRED_SHOW_MS = 3000;
constexpr uint32_t LOST_AFTER_MS = 60000;      // paired, Wi-Fi up, no answer from the server for this long (and nothing shown yet)
constexpr uint32_t ORPHAN_AFTER_MS = 180000;   // ... for this long: show a pairing code and let another Mac take the panel over
constexpr uint32_t STALE_SCENE_MS = 600000;    // ... for this long: show that, even over the last picture from its Mac
constexpr uint32_t REPAIR_PAUSE_MS = 60000;    // after 5 wrong codes from other servers, stop asking them this long (doubling)
constexpr uint32_t REPAIR_PAUSE_MAX_MS = 3600000;
constexpr int FAILS_BEFORE_DISCOVER = 3;
constexpr int CODE_TRIES = 5;                  // wrong pairing answers before the code changes
constexpr int MAX_CANDIDATES = 4;
constexpr int BOOT_PIN = 0;                    // the board's BOOT button (also a strapping pin: only read here)

struct Candidate { char host[40]; uint16_t port; };

static SemaphoreHandle_t mtx;
static Preferences prefs;
// saved (NVS)
static String ssid, pass, keyPem, host;
static uint16_t port = 8099;
static char keyId[17] = "";                    // fingerprint of keyPem: the server id advertised over mDNS
// runtime
static char id[7] = "", apName[24] = "", code[7] = "";
static volatile bool up = false, portalOn = false;
static volatile int fails = 0, codeFails = 0, pairFailsTotal = 0;
static volatile uint32_t lastOkMs = 0, upSinceMs = 0, downSinceMs = 0, pairedAtMs = 0, holdStartMs = 0, holdMs = 0;
enum class Join : uint8_t { Idle, Joining, Failed, Joined };
static volatile Join join = Join::Idle;
static String joinSsid, joinPass;
static uint32_t joinStartMs = 0, failedAtMs = 0;
static Candidate cands[MAX_CANDIDATES];
static int nCands = 0;
// Other servers seen while paired. Once its own server has been gone for LOST_AFTER_MS, the panel shows a code and asks
// these too, so a new Mac can take over without the BOOT button (it still needs the code on the panel's screen).
static Candidate others[MAX_CANDIDATES];
static int nOthers = 0, nextOther = 0;
static uint32_t repairPauseMs = 0, repairPausedAtMs = 0;   // backing off a server that keeps sending wrong codes

struct Lock {
  Lock() { xSemaphoreTake(mtx, portMAX_DELAY); }
  ~Lock() { xSemaphoreGive(mtx); }
};

// ---- the server's key ------------------------------------------------------------------------------------------------
// The id is the first 8 bytes of the SHA-256 of the key in DER form, as hex: the same as server/pairing.py's server_id().
static bool fingerprint(const String &pem, char out[17]) {
  mbedtls_pk_context pk;
  mbedtls_pk_init(&pk);
  bool ok = mbedtls_pk_parse_public_key(&pk, (const unsigned char *)pem.c_str(), pem.length() + 1) == 0 &&
            mbedtls_pk_can_do(&pk, MBEDTLS_PK_ECKEY);
  if (ok) {
    unsigned char der[160], hash[32];
    int n = mbedtls_pk_write_pubkey_der(&pk, der, sizeof der);   // written at the end of the buffer
    ok = n > 0;
    if (ok) {
      mbedtls_sha256(der + sizeof der - n, n, hash, 0);
      for (int i = 0; i < 8; i++) sprintf(out + 2 * i, "%02x", hash[i]);
    }
  }
  mbedtls_pk_free(&pk);
  return ok;
}

static void save(const char *k, const String &v) {
  prefs.begin("link", false);
  if (v.length()) prefs.putString(k, v); else prefs.remove(k);
  prefs.end();
}

static void load() {
  prefs.begin("link", false);
  if (!prefs.getBool("seeded", false)) {         // first boot with this storage: take the build's starting values
#ifdef WIFI_SSID
    prefs.putString("ssid", WIFI_SSID);
    prefs.putString("pass", WIFI_PASSWORD);
#endif
#ifdef SERVER_HOST
    prefs.putString("host", SERVER_HOST);
    prefs.putUShort("port", SERVER_PORT);
#endif
#if __has_include("ota_pubkey.h")
    prefs.putString("key", OTA_PUBKEY_PEM);
#endif
    prefs.putBool("seeded", true);
  }
  ssid = prefs.getString("ssid", "");
  pass = prefs.getString("pass", "");
  keyPem = prefs.getString("key", "");
  host = prefs.getString("host", "");
  port = prefs.getUShort("port", 8099);
  prefs.end();
  if (keyPem.length() && !fingerprint(keyPem, keyId)) keyPem = "";   // unreadable: as if not paired
}

static void newCode() {
  snprintf(code, sizeof code, "%06u", (unsigned)(esp_random() % 1000000));
  codeFails = 0;
}

// ---- the setup network and page --------------------------------------------------------------------------------------
static WebServer *web = nullptr;
static DNSServer *dns = nullptr;

static String esc(const String &s) {
  String o;
  for (char c : s) {
    if (c == '<') o += "&lt;"; else if (c == '>') o += "&gt;"; else if (c == '&') o += "&amp;"; else if (c == '"') o += "&quot;";
    else o += c;
  }
  return o;
}

static const char PAGE_HEAD[] =
    "<!doctype html><meta name=viewport content='width=device-width,initial-scale=1'><title>Pixelbricks setup</title>"
    "<style>body{font:16px -apple-system,system-ui,sans-serif;background:#111;color:#eee;margin:0;padding:20px;max-width:420px}"
    "h1{font-size:20px;color:#ff9600}label{display:block;margin:14px 0 4px}input,select{width:100%;box-sizing:border-box;"
    "font-size:17px;padding:10px;border-radius:8px;border:1px solid #444;background:#222;color:#eee}"
    "button{margin-top:18px;width:100%;padding:12px;font-size:17px;border:0;border-radius:8px;background:#ff9600;color:#000}"
    ".err{color:#ff6b6b}.dim{color:#999;font-size:14px}</style><h1>Pixelbricks setup</h1>";

static void pageForm(const char *err) {
  String h = PAGE_HEAD;
  if (err) h += String("<p class=err>") + err + "</p>";
  h += "<form method=post action=/join><label>Your home Wi-Fi</label><input name=ssid list=nets autocomplete=off required "
       "value=\"" + esc(joinSsid) + "\"><datalist id=nets>";
  const int n = WiFi.scanComplete();
  for (int i = 0; i < n; i++)
    if (WiFi.SSID(i).length()) h += "<option value=\"" + esc(WiFi.SSID(i)) + "\">";
  h += "</datalist><label>Password</label><input name=pass type=password autocomplete=off>"
       "<button>Join</button></form><p class=dim>2.4 GHz networks only. The panel shows how it went.</p>";
  if (n > 0) {
    h += "<p class=dim>Networks the panel can see: ";
    for (int i = 0; i < n && i < 12; i++) h += (i ? ", " : "") + esc(WiFi.SSID(i));
    h += "</p>";
  }
  web->send(200, "text/html", h);
}

static void pageResult() {
  String h = PAGE_HEAD;
  if (join == Join::Joining) h = String("<meta http-equiv=refresh content=3>") + h + "<p>Joining " + esc(joinSsid) + "…</p>";
  else if (join == Join::Joined) h += "<p>Connected to " + esc(joinSsid) + ". The panel now looks for the server. You can close this page.</p>";
  else return pageForm(join == Join::Failed ? "Couldn't join that network. Check the name and password." : nullptr);
  web->send(200, "text/html", h);
}

static void portalStart() {
  if (portalOn) return;
  WiFi.setAutoReconnect(false);                 // retries scan every channel and drag the setup network along: retried by hand
  WiFi.mode(WIFI_AP_STA);
  WiFi.softAP(apName);
  dns = new DNSServer();
  dns->start(53, "*", WiFi.softAPIP());         // every name answers with the panel, so phones open the page by themselves
  web = new WebServer(80);
  web->on("/join", HTTP_POST, [] {
    joinSsid = web->arg("ssid");
    joinPass = web->arg("pass");
    joinSsid.trim();
    if (!joinSsid.length() || joinSsid.length() > 32 || joinPass.length() > 63) return pageForm("That name or password is too long.");
    join = Join::Joining;
    joinStartMs = millis();
    WiFi.begin(joinSsid.c_str(), joinPass.c_str());
    pageResult();
  });
  web->on("/result", HTTP_GET, pageResult);
  web->on("/", HTTP_GET, pageResult);
  web->onNotFound([] {                          // captive-portal checks (/generate_204, /hotspot-detect.html, ...) land here
    web->sendHeader("Location", String("http://") + WiFi.softAPIP().toString() + "/", true);
    web->send(302, "text/plain", "");
  });
  web->begin();
  WiFi.scanNetworks(true);
  portalOn = true;
  Serial.printf("setup network %s open\n", apName);
}

static void portalStop() {
  if (!portalOn) return;
  web->stop();
  delete web; web = nullptr;
  dns->stop();
  delete dns; dns = nullptr;
  WiFi.softAPdisconnect(true);
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  portalOn = false;
  join = Join::Idle;
  Serial.println("setup network closed");
}

// ---- Wi-Fi -----------------------------------------------------------------------------------------------------------
static void wifiStep(uint32_t now) {
  const bool connected = WiFi.status() == WL_CONNECTED;
  if (connected && !up) {
    up = true;
    upSinceMs = now;
    MDNS.end();
    MDNS.begin((String("pixelbricks-") + id).c_str());
    Serial.printf("wifi: %s, %s\n", WiFi.SSID().c_str(), WiFi.localIP().toString().c_str());
  } else if (!connected && up) {
    up = false;
    downSinceMs = now;
    Serial.println("wifi: lost");
  }

  if (join == Join::Joining) {
    if (connected && WiFi.SSID() == joinSsid) {
      Lock l;
      ssid = joinSsid; pass = joinPass;
      save("ssid", ssid); save("pass", pass);
      host = ""; save("host", "");               // a new network: find the server again
      nCands = 0;
      join = Join::Joined;
      joinStartMs = now;
    } else if (now - joinStartMs > JOIN_TIMEOUT_MS) {
      join = Join::Failed;
      failedAtMs = now;
      WiFi.disconnect(false);
      if (ssid.length()) WiFi.begin(ssid.c_str(), pass.c_str());   // back to the saved network
    }
    return;
  }
  if (join == Join::Failed && now - failedAtMs > FAILED_SHOW_MS) join = Join::Idle;
  if (join == Join::Joined && now - joinStartMs > 4000) portalStop();   // long enough for the phone to see the result

  if (connected) {
    if (portalOn && join == Join::Idle) portalStop();
    return;
  }
  static uint32_t lastTry = 0;
  static bool begun = false;
  if (!ssid.length()) { portalStart(); return; }
  if (!begun) { WiFi.mode(WIFI_STA); WiFi.setSleep(false); WiFi.setAutoReconnect(true); WiFi.begin(ssid.c_str(), pass.c_str()); begun = true; lastTry = now; downSinceMs = now; }
  if (!portalOn && now - downSinceMs > PORTAL_AFTER_MS) portalStart();
  if (portalOn && join == Join::Idle && WiFi.softAPgetStationNum() == 0 && now - lastTry > PORTAL_RETRY_MS) {
    lastTry = now;
    WiFi.begin(ssid.c_str(), pass.c_str());     // the router may be back (after a power cut)
  }
}

// ---- finding and pairing with the server -----------------------------------------------------------------------------
static void discover() {
  int n = MDNS.queryService("pixelbricks", "tcp");
  Lock l;
  nCands = 0;
  nOthers = 0;
  for (int i = 0; i < n && nCands < MAX_CANDIDATES; i++) {
    const String sid = MDNS.txt(i, "id");
    if (keyPem.length() && sid != keyId) {           // paired: only its own server (others kept for a re-pair)
      if (nOthers < MAX_CANDIDATES) {
        snprintf(others[nOthers].host, sizeof others[0].host, "%s", MDNS.address(i).toString().c_str());
        others[nOthers++].port = MDNS.port(i);
      }
      continue;
    }
    snprintf(cands[nCands].host, sizeof cands[0].host, "%s", MDNS.address(i).toString().c_str());
    cands[nCands++].port = MDNS.port(i);
  }
  if (keyPem.length() && nCands) {
    host = cands[0].host;
    port = cands[0].port;
    prefs.begin("link", false); prefs.putString("host", host); prefs.putUShort("port", port); prefs.end();
    fails = 0;
    Serial.printf("server found at %s:%u\n", host.c_str(), port);
  }
}

static bool hmacOk(const String &pem, const char *macHex) {
  uint8_t mac[32];
  const String msg = String(id) + "\n" + pem;
  if (mbedtls_md_hmac(mbedtls_md_info_from_type(MBEDTLS_MD_SHA256), (const uint8_t *)code, 6, (const uint8_t *)msg.c_str(),
                      msg.length(), mac) != 0 || strlen(macHex) != 64)
    return false;
  uint8_t diff = 0;
  for (int i = 0; i < 32; i++) {
    unsigned b;
    if (sscanf(macHex + 2 * i, "%2x", &b) != 1) return false;
    diff |= mac[i] ^ (uint8_t)b;
  }
  return diff == 0;
}

// Ask one server whether a code has been entered for this panel. True once paired with it.
static bool pairPoll(const Candidate &c) {
  HTTPClient http;
  http.setConnectTimeout(1500);                   // a stale mDNS record or a sleeping Mac must not hold up the link task
  http.setTimeout(3000);
  http.begin(String("http://") + c.host + ":" + c.port + "/pair?panel=" + id + "&name=" + apName + "&fails=" + pairFailsTotal);
  if (http.GET() != 200) { http.end(); return false; }
  JsonDocument d;
  const bool parsed = !deserializeJson(d, http.getString());
  http.end();
  if (!parsed) return false;
  const String pem = d["key"] | "";
  const char *mac = d["mac"] | "";
  char kid[17];
  if (!hmacOk(pem, mac) || !fingerprint(pem, kid)) {
    pairFailsTotal = pairFailsTotal + 1;
    if (++codeFails >= CODE_TRIES) {
      Lock l;
      newCode();
      if (keyPem.length()) {                      // a re-pair attempt (already paired): back off, so codes can't be ground through
        repairPauseMs = repairPauseMs ? min(repairPauseMs * 2, REPAIR_PAUSE_MAX_MS) : REPAIR_PAUSE_MS;
        repairPausedAtMs = millis();
      }
    }
    Serial.println("pair: wrong code");
    return false;
  }
  Lock l;
  keyPem = pem;
  memcpy(keyId, kid, sizeof keyId);
  host = c.host;
  port = c.port;
  prefs.begin("link", false);
  prefs.putString("key", keyPem); prefs.putString("host", host); prefs.putUShort("port", port);
  prefs.end();
  pairedAtMs = millis();
  lastOkMs = pairedAtMs;
  fails = 0;
  repairPauseMs = 0;
  newCode();                                      // the code shown is spent
  Serial.printf("pair: paired with %s (%s)\n", host.c_str(), keyId);
  return true;
}

// How long the paired server has been silent, counted from the later of its last answer and Wi-Fi coming up (so a
// router restart does not count as its Mac being gone). Signed: another task can stamp lastOkMs after `now` was read.
static int32_t silentMs(uint32_t now) {
  const uint32_t ok = lastOkMs, upAt = upSinceMs;
  const uint32_t since = (!ok || (int32_t)(upAt - ok) > 0) ? upAt : ok;
  return (int32_t)(now - since);
}

// Paired, on Wi-Fi, and its server has not answered for `ms`.
static bool lost(uint32_t now, uint32_t ms) {
  return up && keyPem.length() && silentMs(now) > (int32_t)ms;
}

static void serverStep(uint32_t now) {
  if (!up || portalOn) return;
  static uint32_t lastDiscover = 0, lastPoll = 0;
  const bool paired = keyPem.length() > 0;
  const bool orphan = lost(now, ORPHAN_AFTER_MS) &&
                      !(repairPauseMs && (int32_t)(now - repairPausedAtMs) < (int32_t)repairPauseMs);
  const bool looking = paired ? (!host.length() || fails >= FAILS_BEFORE_DISCOVER || lost(now, LOST_AFTER_MS)) : true;
  if (looking && (!lastDiscover || now - lastDiscover > DISCOVER_EVERY_MS)) {
    lastDiscover = now;
    discover();
  }
  if (!paired && nCands && now - lastPoll > PAIR_POLL_MS) {
    lastPoll = now;
    Candidate cs[MAX_CANDIDATES];
    int n;
    { Lock l; n = nCands; memcpy(cs, cands, sizeof cs); }
    for (int i = 0; i < n && !keyPem.length(); i++) pairPoll(cs[i]);
  } else if (orphan && nOthers && now - lastPoll > PAIR_POLL_MS) {
    lastPoll = now;
    Candidate c;
    { Lock l; if (!nOthers) return; c = others[nextOther++ % nOthers]; }   // one server per round: the task stays responsive
    pairPoll(c);
  }
}

static void linkTask(void *) {
  for (;;) {
    const uint32_t now = millis();
    wifiStep(now);
    serverStep(now);
    if (portalOn) { web->handleClient(); vTaskDelay(pdMS_TO_TICKS(5)); }
    else vTaskDelay(pdMS_TO_TICKS(100));
  }
}

// ---- public ----------------------------------------------------------------------------------------------------------
void begin() {
  mtx = xSemaphoreCreateMutex();
  const uint64_t mac = ESP.getEfuseMac();         // bytes in transmission order, lowest first
  const uint8_t *m = (const uint8_t *)&mac;
  snprintf(id, sizeof id, "%02x%02x%02x", m[3], m[4], m[5]);
  snprintf(apName, sizeof apName, "Pixelbricks-%02X%02X", m[4], m[5]);
  pinMode(BOOT_PIN, INPUT_PULLUP);
  load();
  newCode();
  xTaskCreatePinnedToCore(linkTask, "link", 12288, nullptr, 1, nullptr, 0);
}

bool wifiUp() { return up; }

bool server(char *h, size_t n, uint16_t *p) {
  Lock l;
  if (!up || !keyPem.length() || !host.length()) return false;
  snprintf(h, n, "%s", host.c_str());
  *p = port;
  return true;
}

void serverOk() { fails = 0; lastOkMs = millis(); }
void serverFailed() { fails = fails + 1; }

bool pubkey(char *pem, size_t n) {
  Lock l;
  if (!keyPem.length() || keyPem.length() >= n) return false;
  memcpy(pem, keyPem.c_str(), keyPem.length() + 1);
  return true;
}

const char *panelId() { return id; }

ui::Screen screen(ui::ScreenInfo *in, bool haveScene) {
  const uint32_t now = millis();
  snprintf(in->apName, sizeof in->apName, "%s", apName);
  if (holdMs > 300) { in->holdMs = holdMs / 250 * 250; return ui::Screen::HoldBoot; }   // a new scene 4 times a second, not every frame
  if (portalOn) {
    Lock l;
    snprintf(in->ssid, sizeof in->ssid, "%s", joinSsid.c_str());
    if (join == Join::Joining || join == Join::Joined) return ui::Screen::Joining;
    if (join == Join::Failed) return ui::Screen::JoinFailed;
    return WiFi.softAPgetStationNum() ? ui::Screen::PhoneJoined : ui::Screen::WifiSetup;
  }
  if (!up) return ui::Screen::None;               // "Connecting..." until the setup network opens
  snprintf(in->ip, sizeof in->ip, "%s", WiFi.localIP().toString().c_str());
  if (pairedAtMs && now - pairedAtMs < PAIRED_SHOW_MS) return ui::Screen::Paired;
  bool paired;
  {
    Lock l;                                       // the link task may be writing the code or the key
    paired = keyPem.length() > 0;
    snprintf(in->code, sizeof in->code, "%s", code);
  }
  if (!paired) return nCands ? ui::Screen::Pair : ui::Screen::FindServer;
  // Its Mac has gone quiet: say so once nothing is on screen, or over the last picture once that is stale. The code
  // appears once other Macs may take over (ORPHAN_AFTER_MS); until then the screen asks whether the Mac is on.
  if ((!haveScene && lost(now, LOST_AFTER_MS)) || lost(now, STALE_SCENE_MS)) {
    if (!lost(now, ORPHAN_AFTER_MS)) in->code[0] = 0;
    return ui::Screen::ServerLost;
  }
  in->code[0] = 0;
  return ui::Screen::None;
}

void buttonPoll() {
  const uint32_t now = millis();
  const bool down = digitalRead(BOOT_PIN) == LOW;
  if (down) {
    if (!holdStartMs) holdStartMs = now ? now : 1;
    holdMs = now - holdStartMs;
    return;
  }
  if (!holdStartMs) return;
  const uint32_t held = holdMs;
  holdStartMs = 0;
  holdMs = 0;
  if (held < (uint32_t)ui::HOLD_FORGET_SERVER_MS) return;
  forget(held >= (uint32_t)ui::HOLD_FORGET_WIFI_MS);
}

void forget(bool wifi) {
  prefs.begin("link", false);
  prefs.remove("key");
  prefs.remove("host");
  if (wifi) { prefs.remove("ssid"); prefs.remove("pass"); }
  prefs.end();
  Serial.println(wifi ? "forgot server and wifi" : "forgot server");
  delay(100);
  ESP.restart();
}

} // namespace net
