# Which medium and large fonts the renderer is built with (sourced by build.sh, build-wasm.sh and fontdump.sh, run from
# sim/). The public fonts unless a folder holding pixelbricks_fonts.h is given as PIXELBRICKS_FONTS_DIR (or "none"), or a
# private checkout has one in ../private/firmware (firmware/lib/scene/Fonts.h). Sets FONTS_FLAGS (-I...) and FONTS_ROOT:
# where this font set's fonts.json and browser renderer belong (../server for the public fonts, else the folder above
# the font header's, e.g. ../private).
FONTS_DIR=${PIXELBRICKS_FONTS_DIR:-}
[ -z "$FONTS_DIR" ] && [ -f ../private/firmware/pixelbricks_fonts.h ] && FONTS_DIR=../private/firmware
[ "$FONTS_DIR" = none ] && FONTS_DIR=
if [ -n "$FONTS_DIR" ]; then FONTS_FLAGS="-I$FONTS_DIR"; FONTS_ROOT=$FONTS_DIR/..; else FONTS_FLAGS=; FONTS_ROOT=../server; fi
