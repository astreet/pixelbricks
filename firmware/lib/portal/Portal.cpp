#include "Portal.h"

#include <algorithm>
#include <vector>

namespace portal {

static const char HEAD[] =
    "<!doctype html><meta name=viewport content='width=device-width,initial-scale=1'><title>Pixelbricks setup</title>"
    "<style>body{font:16px -apple-system,system-ui,sans-serif;background:#111;color:#eee;margin:0;padding:20px;max-width:420px}"
    "h1{font-size:20px;color:#ff9600}label{display:block;margin:14px 0 4px}input,select{width:100%;box-sizing:border-box;"
    "font-size:17px;padding:10px;border-radius:8px;border:1px solid #444;background:#222;color:#eee}"
    "input[hidden]{display:none}a{color:#ff9600}"
    "button{margin-top:18px;width:100%;padding:12px;font-size:17px;border:0;border-radius:8px;background:#ff9600;color:#000}"
    ".err{color:#ff6b6b}.dim{color:#999;font-size:14px}</style><h1>Pixelbricks setup</h1>";

std::string esc(const std::string &s) {
  std::string o;
  for (char c : s) {
    if (c == '<') o += "&lt;"; else if (c == '>') o += "&gt;"; else if (c == '&') o += "&amp;"; else if (c == '"') o += "&quot;";
    else o += c;
  }
  return o;
}

std::string scanning() {
  return std::string("<meta http-equiv=refresh content=2>") + HEAD + "<p>Looking for Wi-Fi networks…</p>";
}

std::string form(const Net *nets, int n, const std::string &chosen, const char *err) {
  // Each name once, at its strongest (a house with several access points shows one name many times), strongest first.
  std::vector<Net> list;
  for (int i = 0; i < n; i++) {
    if (nets[i].ssid.empty()) continue;
    auto same = std::find_if(list.begin(), list.end(), [&](const Net &x) { return x.ssid == nets[i].ssid; });
    if (same == list.end()) list.push_back(nets[i]);
    else if (nets[i].rssi > same->rssi) *same = nets[i];
  }
  std::stable_sort(list.begin(), list.end(), [](const Net &a, const Net &b) { return a.rssi > b.rssi; });

  std::string h = HEAD;
  if (err) h += std::string("<p class=err>") + err + "</p>";
  h += "<form method=post action=/join><label>Your home Wi-Fi</label><select name=ssid id=ssid>";
  bool listed = false;
  for (const Net &x : list) {
    const bool sel = x.ssid == chosen;
    listed = listed || sel;
    h += "<option value=\"" + esc(x.ssid) + "\"" + (sel ? " selected" : "") + ">" + esc(x.ssid) + (x.open ? " (open)" : "") +
         "</option>";
  }
  const bool other = list.empty() || (!chosen.empty() && !listed);
  h += std::string("<option value=\"\"") + (other ? " selected" : "") + ">Other (hidden network)…</option></select>" +
       "<input name=other id=other placeholder='Network name' autocomplete=off autocapitalize=off style=margin-top:8px" +
       " value=\"" + (other ? esc(chosen) : std::string()) + "\">" +
       "<label>Password</label><input name=pass type=password autocomplete=off>" +
       "<button>Join</button></form>" +
       "<p class=dim>2.4 GHz networks only. Not in the list? <a href=/scan>Look again</a>. The panel shows how it went.</p>" +
       "<script>var s=document.getElementById('ssid'),o=document.getElementById('other');" +
       "function f(){o.hidden=s.value!=='';}s.onchange=f;f();</script>";
  return h;
}

std::string joining(const std::string &ssid) {
  return std::string("<meta http-equiv=refresh content=3>") + HEAD + "<p>Joining " + esc(ssid) + "…</p>";
}

std::string joined(const std::string &ssid) {
  return std::string(HEAD) + "<p>Connected to " + esc(ssid) + ". Next, on the computer that will run the panel, open <a href=https://github.com/astreet/pixelbricks/tree/main/new>github.com/astreet/pixelbricks/tree/main/new</a>.</p>";
}

}  // namespace portal
