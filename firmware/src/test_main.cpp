// Panel bring-up. Drivers and clock phase need a re-init, so those commands save to flash and reboot.
// Serial commands (type, then Enter):
//   ?          help
//   d          next driver (saved, reboots)      c   toggle clock phase (saved, reboots)
//   b <0-64>   brightness (capped, saved)        n / p   next / previous pattern
//   m <d> <c>  set driver index d (0-3) and clkphase c (0/1) directly (saved, reboots)
//   l <1-8>    latch blanking (saved, reboots)
//   r <Hz>     minimum refresh rate, 30-400 (saved, reboots)
//   k <MHz>    clock: 8, 10, 16, 18, 20, 23, 27 or 32 (saved, reboots)
//   h          hold / resume auto-cycling        i   print current settings
#include <Arduino.h>
#include "TestPatterns.h"
#include "panel.h"

static Panel *panel;
static PanelSettings settings;
static int pattern = 0;
static bool hold = false;
static uint32_t lastSwitch = 0;
static uint32_t frame = 0;
constexpr uint32_t CYCLE_MS = 5000;

static void printInfo() {
  Serial.printf("driver=%s clkphase=%d latblk=%d clk=%dMHz minhz=%d brightness=%d (max %d) pattern=%d '%s' %s\n", DRIVER_NAMES[settings.driver],
                settings.clkphase, settings.latchBlanking, settings.clockMHz, settings.minRefreshHz, settings.brightness, MAX_BRIGHTNESS, pattern, ui::testPatternName(pattern),
                hold ? "[held]" : "[cycling]");
}

static void printHelp() {
  Serial.println("d next driver | c toggle clkphase | b <0-64> brightness | n/p pattern | h hold | i info");
}

static void restartWith(const char *why) {
  saveSettings(settings);
  Serial.printf("%s, restarting...\n", why);
  delay(200);
  ESP.restart();
}

static void handleLine(String line) {
  line.trim();
  if (line.isEmpty()) return;
  switch (line[0]) {
  case '?': printHelp(); break;
  case 'i': printInfo(); break;
  case 'd':
    settings.driver = (settings.driver + 1) % DRIVER_COUNT;
    restartWith("driver changed");
    break;
  case 'c':
    settings.clkphase = !settings.clkphase;
    restartWith("clkphase changed");
    break;
  case 'b':
    settings.brightness = constrain(line.substring(1).toInt(), 0, MAX_BRIGHTNESS);
    panel->setBrightnessCapped(settings.brightness);
    saveSettings(settings);
    printInfo();
    break;
  case 'r':
    settings.minRefreshHz = constrain(line.substring(1).toInt(), 30, 400);
    restartWith("refresh rate changed");
    break;
  case 'k':
    settings.clockMHz = line.substring(1).toInt();
    { int m = settings.clockMHz; if (!(m == 8 || m == 10 || m == 16 || m == 18 || m == 20 || m == 23 || m == 27 || m == 32)) settings.clockMHz = 20; }
    restartWith("clock changed");
    break;
  case 'l':
    settings.latchBlanking = constrain(line.substring(1).toInt(), 1, 8);
    restartWith("latch blanking changed");
    break;
  case 'm': {
    int d = 0, c = 0;
    if (sscanf(line.c_str() + 1, "%d %d", &d, &c) == 2 && d >= 0 && d < DRIVER_COUNT) {
      settings.driver = d;
      settings.clkphase = c != 0;
      restartWith("settings changed");
    } else Serial.println("usage: m <driver 0-3> <clkphase 0|1>");
    break;
  }
  case 'n': pattern = (pattern + 1) % ui::testPatternCount(); hold = true; printInfo(); break;
  case 'p': pattern = (pattern + ui::testPatternCount() - 1) % ui::testPatternCount(); hold = true; printInfo(); break;
  case 'h': hold = !hold; printInfo(); break;
  default: printHelp();
  }
}

void setup() {
  Serial.begin(115200);
  delay(1500); // let the USB serial attach so the first messages are seen
  settings = loadSettings();
  Serial.printf("\nHUB75 test: %dx%d, driver %s, clkphase %d\n", PANEL_W, PANEL_H, DRIVER_NAMES[settings.driver],
                settings.clkphase);
  panel = new Panel();
  if (!panel->begin(settings)) {
    while (true) {
      Serial.println("HUB75 DMA buffer allocation failed");
      delay(2000);
    }
  }
  printHelp();
  printInfo();
}

void loop() {
  while (Serial.available()) handleLine(Serial.readStringUntil('\n'));
  if (!hold && millis() - lastSwitch > CYCLE_MS) {
    pattern = (pattern + 1) % ui::testPatternCount();
    lastSwitch = millis();
    printInfo();
  }
  const uint32_t frameStart = millis();
  panel->beginFrame();
  ui::drawTestPattern(*panel, pattern, frame++);
  panel->show();
  while (millis() - frameStart < 33) delay(1); // fixed 30 fps so animation speed is the same whatever the refresh rate
}
