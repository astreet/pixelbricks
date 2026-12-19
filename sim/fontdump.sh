#!/bin/sh
# Regenerate fonts.json from the firmware's font tables: sim/fontdump.sh (server/fonts.json for the public fonts; see fonts.sh)
set -e
cd "$(dirname "$0")"; [ -d vendor/ArduinoJson ] || ./setup.sh
. ./fonts.sh
V=vendor/Adafruit-GFX-Library
c++ -std=c++17 -O1 -Wno-everything $FONTS_FLAGS -DARDUINO=100 -DARDUINOJSON_ENABLE_ARDUINO_STRING=0 -DARDUINOJSON_ENABLE_ARDUINO_STREAM=0 \
  -DARDUINOJSON_ENABLE_ARDUINO_PRINT=0 -Istubs -I$V -Ivendor/ArduinoJson/src -I../firmware/lib/scene \
  fontdump.cpp ../firmware/lib/scene/Scene.cpp ../firmware/lib/scene/Assets.cpp $V/Adafruit_GFX.cpp -o out/fontdump
./out/fontdump > $FONTS_ROOT/fonts.json
echo "wrote $FONTS_ROOT/fonts.json"
