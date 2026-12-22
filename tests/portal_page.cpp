// Prints a page of the panel's setup network from firmware/lib/portal, with sample networks, for tests/e2e.py.
//   portal_page form [chosen]    the form (chosen: the name tried last)
//   portal_page empty            the form when the scan found nothing
//   portal_page scanning
#include <cstdio>
#include <cstring>

#include "Portal.h"

int main(int argc, char **argv) {
  const portal::Net nets[] = {
      {"Neighbour 5G", -80, false},
      {"Home Wi-Fi", -70, false},
      {"Home Wi-Fi", -48, false},         // a second access point with the same name, stronger
      {"", -40, false},                   // a hidden network: no name, left out
      {"Cafe <Free> & \"Fast\"", -60, true},
  };
  const char *mode = argc > 1 ? argv[1] : "form";
  std::string h;
  if (!strcmp(mode, "scanning")) h = portal::scanning();
  else if (!strcmp(mode, "empty")) h = portal::form(nets, 0, "", nullptr);
  else h = portal::form(nets, sizeof nets / sizeof *nets, argc > 2 ? argv[2] : "", argc > 3 ? argv[3] : nullptr);
  fputs(h.c_str(), stdout);
  return 0;
}
