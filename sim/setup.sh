#!/bin/sh
# Fetch vendored sim dependencies (gitignored), pinned: GFX 2.x moved its sources into src/; 1.13.0 is what the firmware gets.
set -e
cd "$(dirname "$0")"; mkdir -p vendor; cd vendor
[ -d Adafruit-GFX-Library ] || git clone -q --depth 1 --branch 1.13.0 -c advice.detachedHead=false https://github.com/adafruit/Adafruit-GFX-Library.git
[ -d ArduinoJson ] || git clone -q --depth 1 --branch v7.4.2 -c advice.detachedHead=false https://github.com/bblanchon/ArduinoJson.git
[ -f stb_image_write.h ] || curl -sO https://raw.githubusercontent.com/nothings/stb/21866938dc8288aec83f31bb02e655a0d3847cd7/stb_image_write.h
