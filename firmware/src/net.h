// The panel's link to its server: Wi-Fi (with a setup network and page when it has none that works), finding the server
// on the local network (mDNS `_pixelbricks._tcp`), pairing with it, and the BOOT button that undoes pairing.
//
// What it remembers is kept in NVS ("link"): the home Wi-Fi, the paired server's public key (the one firmware updates
// must be signed with) and the server's last address. A build can carry starting values (include/secrets.h and
// include/ota_pubkey.h, both optional); they are copied in once, on the first boot that finds none saved.
#pragma once
#include <Arduino.h>
#include "SystemScreens.h"

namespace net {

void begin();                                         // load what is saved and start the link task
bool wifiUp();
// The paired server's address. False while there is none (no Wi-Fi, not paired, or not found yet).
bool server(char *host, size_t n, uint16_t *port);
void serverOk();                                      // a request to the server worked
void serverFailed();                                  // one failed; a few in a row and it is looked for again
bool pubkey(char *pem, size_t n);                     // the paired server's public key (PEM); false if not paired
const char *panelId();                                // 6 hex digits, the end of the MAC address
// What to show instead of the server's scene (Screen::None: the scene). haveScene: one has been shown since boot.
ui::Screen screen(ui::ScreenInfo *info, bool haveScene);
void buttonPoll();                                    // BOOT button; call from the draw loop
void forget(bool wifi);                               // forget the server (and the Wi-Fi), then restart: the BOOT hold's
                                                      // action, also sent by the paired server from its Setup page

} // namespace net
