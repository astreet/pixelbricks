// Minimal Arduino shim so Adafruit_GFX builds natively on the Mac.
#pragma once
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <math.h>      // the real Arduino.h brings these in; older compilers don't get them through the C++ headers
#include <stdlib.h>
#include <string>
#define PROGMEM
#define pgm_read_byte(a) (*(const unsigned char *)(a))
#define pgm_read_word(a) (*(const unsigned short *)(a))
#define pgm_read_dword(a) (*(const unsigned long *)(a))
#define pgm_read_ptr(a) (*(void *const *)(a))
#define radians(d) ((d) * 0.017453292519943295)
typedef bool boolean;
typedef uint8_t byte;
class __FlashStringHelper;
#define F(s) (reinterpret_cast<const __FlashStringHelper *>(s))
class String : public std::string {
public:
  String() {}
  String(const char *s) : std::string(s) {}
  unsigned int length() const { return (unsigned int)size(); }
  char charAt(unsigned int i) const { return (*this)[i]; }
};
#include "Print.h"
