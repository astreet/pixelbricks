#!/bin/sh
# Build and render: sim/build.sh [input.json | system:find] [output.png]
set -e
cd "$(dirname "$0")"; [ -d vendor/ArduinoJson ] || ./setup.sh
. ./fonts.sh
# a private checkout's old tube board, for the golden test (sim.cpp uses it when it is there)
TUBE=; [ -f ../private/firmware/ui/TubeBoard.cpp ] && TUBE="-I../private/firmware/ui ../private/firmware/ui/TubeBoard.cpp"
mkdir -p out
V=vendor/Adafruit-GFX-Library
cc -O1 -c ../firmware/lib/qrcodegen/qrcodegen.c -o out/qrcodegen.o
c++ -std=c++17 -O1 -Wno-everything $FONTS_FLAGS -DARDUINO=100 -DARDUINOJSON_ENABLE_ARDUINO_STRING=0 -DARDUINOJSON_ENABLE_ARDUINO_STREAM=0 -DARDUINOJSON_ENABLE_ARDUINO_PRINT=0 -Istubs -I$V -Ivendor/ArduinoJson/src -Ivendor -I../firmware/lib/ui -I../firmware/lib/scene -I../firmware/lib/qrcodegen \
  sim.cpp $TUBE ../firmware/lib/ui/TestPatterns.cpp ../firmware/lib/ui/Icons.cpp ../firmware/lib/ui/Qr.cpp ../firmware/lib/ui/SystemScreens.cpp out/qrcodegen.o ../firmware/lib/scene/Scene.cpp ../firmware/lib/scene/Assets.cpp $V/Adafruit_GFX.cpp -o out/sim
./out/sim "${1:-system:find}" "${2:-out/build.png}" "${3:-0}"
echo "wrote ${2:-out/build.png}"
