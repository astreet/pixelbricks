#!/bin/sh
# Build the browser renderer: sim/build-wasm.sh  ->  server/web/sim/pixelbricks.js + pixelbricks.wasm (needs `brew install emscripten`)
# (into <private>/web/sim instead when built with a private font set: see fonts.sh; the server prefers that copy)
set -e
cd "$(dirname "$0")"; [ -d vendor/ArduinoJson ] || ./setup.sh
. ./fonts.sh
V=vendor/Adafruit-GFX-Library
OUT=$FONTS_ROOT/web/sim
mkdir -p "$OUT"
em++ -std=c++17 -O2 -Wno-everything $FONTS_FLAGS -DARDUINO=100 -DARDUINOJSON_ENABLE_ARDUINO_STRING=0 -DARDUINOJSON_ENABLE_ARDUINO_STREAM=0 -DARDUINOJSON_ENABLE_ARDUINO_PRINT=0 \
  -Istubs -I$V -Ivendor/ArduinoJson/src -Ivendor -I../firmware/lib/scene \
  wasm.cpp ../firmware/lib/scene/Scene.cpp ../firmware/lib/scene/Assets.cpp $V/Adafruit_GFX.cpp \
  -sALLOW_MEMORY_GROWTH=1 -sMODULARIZE=1 -sEXPORT_NAME=Pixelbricks -sENVIRONMENT=web,node \
  -sEXPORTED_RUNTIME_METHODS=ccall,cwrap,UTF8ToString,stringToUTF8,lengthBytesUTF8,HEAPU8,HEAPU16 -sEXPORTED_FUNCTIONS=_malloc,_free \
  -o "$OUT/pixelbricks.js"
ls -l "$OUT"
