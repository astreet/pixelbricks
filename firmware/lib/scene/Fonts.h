// The medium and large built-in fonts, a build choice. The default is SansBold (converted from Liberation Sans Bold, SIL
// OFL 1.1: fonts/OFL.txt, made by sim/make_fonts.sh). A build can use its own: put a header named pixelbricks_fonts.h
// that defines FONT_MEDIUM and FONT_LARGE (GFXfont objects) in a folder on the include path (-I). The sim scripts take
// that folder as PIXELBRICKS_FONTS_DIR, and the server's text measurements must come from the same fonts
// (PIXELBRICKS_FONTS_DIR=... sim/fontdump.sh).
#pragma once
#include <Adafruit_GFX.h>
#if __has_include(<pixelbricks_fonts.h>)
#include <pixelbricks_fonts.h>
#else
#include "fonts/SansBold9pt7b.h"
#include "fonts/SansBold12pt7b.h"
#define FONT_MEDIUM SansBold9pt7b
#define FONT_LARGE SansBold12pt7b
#endif
