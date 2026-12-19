// Scan diagnostics. Reads the panel's row-address pins (A-E, driven by the LCD_CAM DMA) back through the GPIO input
// path on core 0 to see which row is being scanned at every moment, and lines that up with our draw/flip calls.
// Serial: 's' = scan statistics, 'f' = frame/flip timing vs scan, 'r <Hz>' = set min refresh (saved, reboots).
#include <Arduino.h>
#include <esp_task_wdt.h>
#include <soc/gpio_reg.h>
#include <soc/io_mux_reg.h>
#include <soc/gpio_periph.h>
#include <driver/pulse_cnt.h>
#include "TestPatterns.h"
#include "panel.h"

static Panel *panel;
static PanelSettings settings;
// Row address pins, A (LSB) .. E (MSB); see hardware/pins.md
static const int ADDR_PINS[5] = {18, 8, 3, 42, 9};

static inline int readRow() {
  uint32_t lo = REG_READ(GPIO_IN_REG), hi = REG_READ(GPIO_IN1_REG);
  int r = 0;
  for (int i = 0; i < 5; i++) {
    int p = ADDR_PINS[i];
    int v = p < 32 ? (lo >> p) & 1 : (hi >> (p - 32)) & 1;
    r |= v << i;
  }
  return r;
}

struct Edge { uint32_t t; uint8_t row; };
constexpr int MAX_EDGES = 12000;
static Edge edges[MAX_EDGES];
static volatile int nEdges = 0;
static volatile bool sampling = false;

static void samplerTask(void *) {
  esp_task_wdt_deinit();
  int last = -1;
  for (;;) {
    if (sampling) {
      int r = readRow();
      if (r != last) {
        last = r;
        int n = nEdges;
        if (n < MAX_EDGES) { edges[n] = {micros(), (uint8_t)r}; nEdges = n + 1; }
      }
    } else {
      last = -1;
      vTaskDelay(1);
    }
  }
}

static void captureMs(uint32_t ms) {
  nEdges = 0;
  sampling = true;
  delay(ms);
  sampling = false;
  delay(5);
}

// Frame boundaries = places where the row address wraps to 0.
static int findWraps(uint32_t *wrapT, int maxW) {
  int w = 0;
  for (int i = 1; i < nEdges && w < maxW; i++)
    if (edges[i].row == 0 && edges[i - 1].row != 0) wrapT[w++] = edges[i].t;
  return w;
}

static pcnt_unit_handle_t pcnt = nullptr;
static void setupLatCounter() {
  const int LAT = 40;
  PIN_INPUT_ENABLE(GPIO_PIN_MUX_REG[LAT]);
  pcnt_unit_config_t uc = {};
  uc.low_limit = -1; uc.high_limit = 32000;
  pcnt_new_unit(&uc, &pcnt);
  pcnt_chan_config_t cc = {};
  cc.edge_gpio_num = LAT; cc.level_gpio_num = -1;
  pcnt_channel_handle_t ch;
  pcnt_new_channel(pcnt, &cc, &ch);
  pcnt_channel_set_edge_action(ch, PCNT_CHANNEL_EDGE_ACTION_INCREASE, PCNT_CHANNEL_EDGE_ACTION_HOLD);
  pcnt_unit_enable(pcnt);
}

static void scanStats() {
  pcnt_unit_clear_count(pcnt);
  pcnt_unit_start(pcnt);
  captureMs(150);
  pcnt_unit_stop(pcnt);
  int latCount = 0;
  pcnt_unit_get_count(pcnt, &latCount);
  int n = nEdges;
  uint32_t wraps[200]; int w = findWraps(wraps, 200);
  bool seen[32] = {};
  int maxRow = 0;
  for (int i = 0; i < n; i++) { seen[edges[i].row & 31] = true; maxRow = max<int>(maxRow, edges[i].row); }
  int distinct = 0; for (bool b : seen) distinct += b;
  int seq = 0, total = 0;
  for (int i = 1; i < n; i++) { total++; if (edges[i].row == ((edges[i - 1].row + 1) & 31)) seq++; }
  Serial.printf("edges=%d distinct rows=%d max row=%d frames=%d; row-to-row steps that are +1: %d/%d\n", n, distinct, maxRow, w, seq, total);
  if (w >= 2) {
    uint32_t mn = 1e9, mx = 0; double sum = 0;
    for (int i = 1; i < w; i++) { uint32_t d = wraps[i] - wraps[i - 1]; mn = min(mn, d); mx = max(mx, d); sum += d; }
    double mean = sum / (w - 1);
    Serial.printf("frame period us: mean=%.0f min=%u max=%u  -> refresh %.1f Hz\n", mean, mn, mx, 1e6 / mean);
    double frames = 150000.0 / mean;
    double perRow = latCount / (frames * 32.0);
    Serial.printf("LAT pulses in 150 ms: %d -> %.1f transmissions per row (%.2f us each)\n", latCount, perRow, mean / 32.0 / perRow);
    // per-row dwell, averaged
    double dwell[32] = {}; int cnt[32] = {};
    for (int i = 1; i + 1 < n; i++) { int r = edges[i].row & 31; dwell[r] += edges[i + 1].t - edges[i].t; cnt[r]++; }
    Serial.print("row dwell us: ");
    for (int r = 0; r < 32; r += 4) Serial.printf("r%d=%.0f ", r, cnt[r] ? dwell[r] / cnt[r] : 0);
    Serial.println();
  }
}

// Run the real draw/flip loop and log, per frame, where the scan was and how long things took.
static void frameTiming() {
  nEdges = 0;
  sampling = true;
  const int FRAMES = 40;
  static uint32_t tFlip[FRAMES], tDrawStart[FRAMES], tDrawEnd[FRAMES], tShowEnd[FRAMES];
  uint32_t frame = 0;
  for (int i = 0; i < FRAMES; i++) {
    uint32_t t0 = millis();
    panel->beginFrame();
    tDrawStart[i] = micros();
    ui::drawTestPattern(*panel, 4, frame++);
    tDrawEnd[i] = micros();
    panel->show();
    tShowEnd[i] = micros();
    tFlip[i] = tShowEnd[i];
    while (millis() - t0 < 33) delay(1);
  }
  sampling = false;
  delay(5);
  static uint32_t wraps[2000]; int w = findWraps(wraps, 2000);
  Serial.printf("captured %d edges, %d frame boundaries\n", (int)nEdges, w);
  // For each frame: canvas draw time, show() (draw_pixels+flip) time, frame boundaries between flip and next draw start
  uint32_t showMax = 0, showMin = 1e9, drawMax = 0;
  int minWraps = 999, maxWraps = 0;
  for (int i = 0; i + 1 < FRAMES; i++) {
    showMax = max(showMax, tShowEnd[i] - tDrawEnd[i]); showMin = min(showMin, tShowEnd[i] - tDrawEnd[i]);
    drawMax = max(drawMax, tDrawEnd[i] - tDrawStart[i]);
    int between = 0;
    for (int k = 0; k < w; k++) if (wraps[k] > tFlip[i] && wraps[k] < tDrawStart[i + 1]) between++;
    minWraps = min(minWraps, between); maxWraps = max(maxWraps, between);
  }
  Serial.printf("canvas draw max %u us; show() (draw_pixels+flip) min %u max %u us\n", drawMax, showMin, showMax);
  Serial.printf("frame boundaries between flip and next draw start: min %d max %d (need >= 1)\n", minWraps, maxWraps);
  // Where in the scan was the flip, and where was draw_pixels running?
  Serial.print("scan row at flip / during show(): ");
  for (int i = 0; i < 8; i++) {
    int rowAtFlip = -1, rowAtShowStart = -1;
    for (int k = 0; k < nEdges; k++) { if (edges[k].t <= tFlip[i]) rowAtFlip = edges[k].row; if (edges[k].t <= tDrawEnd[i]) rowAtShowStart = edges[k].row; }
    Serial.printf("[%d: start r%d -> flip r%d] ", i, rowAtShowStart, rowAtFlip);
  }
  Serial.println();
}

void setup() {
  Serial.begin(115200);
  delay(1500);
  settings = loadSettings();
  panel = new Panel();
  if (!panel->begin(settings)) {
    // Stay reachable so a bad setting (e.g. a refresh rate the driver cannot allocate for) can be undone.
    while (true) {
      Serial.printf("alloc failed at %u Hz; send 'r <Hz>' to change\n", settings.minRefreshHz);
      uint32_t t = millis();
      while (millis() - t < 2000) {
        if (Serial.available()) {
          String l = Serial.readStringUntil('\n'); l.trim();
          if (l.startsWith("r")) { settings.minRefreshHz = constrain(l.substring(1).toInt(), 30, 400); saveSettings(settings); delay(200); ESP.restart(); }
        }
        delay(10);
      }
    }
  }
  for (int i = 0; i < 5; i++) PIN_INPUT_ENABLE(GPIO_PIN_MUX_REG[ADDR_PINS[i]]);
  setupLatCounter();
  xTaskCreatePinnedToCore(samplerTask, "sampler", 4096, nullptr, 5, nullptr, 0);
  Serial.printf("diag: refresh setting %u Hz, clk %u MHz. Commands: s, f, r <Hz>\n", settings.minRefreshHz, settings.clockMHz);
  // keep something displayed so there is a defined scan
  ui::drawTestPattern(*panel, 4, 0);
  panel->show();
}

void loop() {
  if (Serial.available()) {
    String l = Serial.readStringUntil('\n'); l.trim();
    if (l == "s") scanStats();
    else if (l == "f") frameTiming();
    else if (l.startsWith("r")) { settings.minRefreshHz = constrain(l.substring(1).toInt(), 30, 400); saveSettings(settings); Serial.println("saved, restarting"); delay(200); ESP.restart(); }
  }
  delay(5);
}
