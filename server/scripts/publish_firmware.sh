#!/bin/zsh
# Build the panel firmware, sign it, and offer it to the panel over Wi-Fi (server/firmware.py).
#   publish_firmware.sh         build, sign, publish: a paired panel updates itself within a few seconds
#   publish_firmware.sh --usb   also flash it over USB (a new board, or to recover; never with the panel's 5 V supply on)
#   publish_firmware.sh --bin FILE   sign and offer a firmware built elsewhere (no PlatformIO needed here)
#
# Signing: the ECDSA P-256 key in ~/.config/pixelbricks/ota_key.pem (owner-only; the server makes it on first start). A
# panel learns its public half when it is paired (docs/SETUP.md) and installs a download only if the signature checks
# out, so nothing else on the network can put firmware on it. Keep the key private: a new key means pairing again.
# PlatformIO: 6.2.0 or newer, found by find_pio.sh (`uv tool install --python 3.13 platformio`).
set -euo pipefail
ROOT=${0:A:h:h:h}
KEY=~/.config/pixelbricks/ota_key.pem
[[ -f $KEY || ! -f ~/.config/led-wall/ota_key.pem ]] || KEY=~/.config/led-wall/ota_key.pem   # not yet moved by the server
OUT=$ROOT/server/data/firmware
BIN=
if [[ ${1:-} == --bin ]]; then
  BIN=${2:?usage: publish_firmware.sh --bin FILE}
  [[ -f $BIN ]] || { print -u2 "no such file: $BIN"; exit 1; }
else
  source $ROOT/server/scripts/find_pio.sh
  [[ -n $PIO ]] || { print -u2 "PlatformIO 6.2.0 or newer is needed${PIO_OLD:+ ($PIO_OLD)}: brew install uv && uv tool install --upgrade --python 3.13 platformio"; exit 1; }
fi

if [[ ! -f $KEY ]]; then
  (umask 077; mkdir -p ${KEY:h}; openssl ecparam -name prime256v1 -genkey -noout -out $KEY)
  echo "made a new signing key: $KEY (pair the panel with this Mac to use it)"
fi
chmod 600 $KEY
pub=$(openssl ec -in $KEY -pubout 2>/dev/null)

if [[ -z $BIN ]]; then
  $PIO run -d $ROOT/firmware -e app
  BIN=$ROOT/firmware/.pio/build/app/firmware.bin
fi

mkdir -p $OUT
openssl dgst -sha256 -sign $KEY -out $OUT/app.sig.new $BIN
openssl dgst -sha256 -verify =(print -r -- "$pub") -signature $OUT/app.sig.new $BIN >/dev/null
cp $BIN $OUT/app.bin.new
# signature first, then the binary: the server offers a build only once both are in place
mv $OUT/app.sig.new $OUT/app.sig
mv $OUT/app.bin.new $OUT/app.bin
echo "published $(md5 -q $OUT/app.bin) ($(stat -f %z $OUT/app.bin) bytes), signed"

if [[ ${1:-} == --usb ]]; then
  $PIO run -d $ROOT/firmware -e app -t upload
fi
