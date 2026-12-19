#!/bin/sh
# Make the public build's medium and large fonts: sim/make_fonts.sh  ->  firmware/lib/scene/fonts/SansBold{9,12}pt7b.h
#
# Converted from Liberation Sans Bold 2.1.5 (Red Hat; based on Arimo, Google), SIL Open Font License 1.1, with Adafruit
# GFX's fontconvert at 9 and 12 pt (the sizes, and fontconvert's 141 dpi, match the fonts they replace). The OFL
# reserves the name "Liberation" for the original, so the converted fonts are called SansBold. The licence text goes
# beside them (fonts/OFL.txt). Needs FreeType: brew install freetype.
set -e
cd "$(dirname "$0")"; [ -d vendor/Adafruit-GFX-Library ] || ./setup.sh
URL=https://github.com/liberationfonts/liberation-fonts/files/7261482/liberation-fonts-ttf-2.1.5.tar.gz
SHA=7191c669bf38899f73a2094ed00f7b800553364f90e2637010a69c0e268f25d0
OUT=../firmware/lib/scene/fonts
WORK=out/fonts
rm -rf $WORK && mkdir -p $WORK $OUT
curl -sL -o $WORK/lib.tgz $URL
echo "$SHA  $WORK/lib.tgz" | shasum -a 256 -c - >/dev/null || { echo "download does not match its checksum" >&2; exit 1; }
tar xzf $WORK/lib.tgz -C $WORK
SRC=$WORK/liberation-fonts-ttf-2.1.5
FT=$(brew --prefix freetype 2>/dev/null || echo /usr/local)
cc -O1 -I$FT/include/freetype2 vendor/Adafruit-GFX-Library/fontconvert/fontconvert.c -L$FT/lib -lfreetype -o $WORK/fontconvert
for pt in 9 12; do
  {
    echo "// SansBold ${pt} pt: Liberation Sans Bold 2.1.5 (Red Hat; based on Arimo, Google), SIL OFL 1.1 (see OFL.txt),"
    echo "// converted by sim/make_fonts.sh with Adafruit GFX fontconvert. Renamed as the OFL asks of modified versions."
    $WORK/fontconvert $SRC/LiberationSans-Bold.ttf $pt 32 126 | sed "s/LiberationSans_Bold${pt}pt7b/SansBold${pt}pt7b/g"
  } > $OUT/SansBold${pt}pt7b.h
done
cp $SRC/LICENSE $OUT/OFL.txt
echo "wrote $OUT/SansBold9pt7b.h, SansBold12pt7b.h, OFL.txt"
