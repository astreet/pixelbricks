#pragma once
// The pages of the panel's setup network (the phone opens them to give the panel its Wi-Fi). Plain std::string so
// the same code runs on the Mac in the end-to-end test (tests/e2e.py builds tests/portal_page.cpp against it).
#include <string>

namespace portal {

struct Net {
  std::string ssid;
  int rssi;       // dBm: higher is stronger
  bool open;      // no password
};

std::string esc(const std::string &s);
// "Looking for Wi-Fi networks…", refreshing itself until the scan is done.
std::string scanning();
// The form: a menu of the networks (strongest first, each name once), "Other (hidden network)…" with a name box,
// and the password. `chosen` is the name tried last (selected again, or typed into Other if it isn't in the list).
std::string form(const Net *nets, int n, const std::string &chosen, const char *err);
std::string joining(const std::string &ssid);
std::string joined(const std::string &ssid);

}  // namespace portal
