# Notices

pixelbricks is MIT licensed (LICENSE). It builds on the following, under their own licences. Their notices travel with
the firmware binary too: whoever passes on a built panel should pass this file on with it.

## Compiled into the firmware and the simulators

| What | Where | Licence |
|---|---|---|
| Adafruit GFX Library, including the classic 5x7 font (`glcdfont.c`, the `small` font) | fetched at build time | BSD, Adafruit Industries |
| TomThumb 3x5 font (the `tiny` font) | via Adafruit GFX `Fonts/` | 3-clause BSD, Brian J. Swetland, Vassilii Khachaturov, Dan Marks |
| SansBold 9 and 12 pt (the `medium` and `large` fonts): converted from Liberation Sans Bold 2.1.5 (Red Hat; based on Arimo, Google) by `sim/make_fonts.sh` | `firmware/lib/scene/fonts/` | SIL Open Font License 1.1 (`firmware/lib/scene/fonts/OFL.txt`); renamed, as the OFL asks of modified versions |
| ArduinoJson | fetched at build time | MIT, Benoit Blanchon |
| esp-hub75 (the panel driver) | fetched at build time | MIT, Stuart Parmenter |
| Adafruit BusIO | pulled in by Adafruit GFX | MIT, Adafruit Industries |
| QR Code generator library (qrcodegen) | `firmware/lib/qrcodegen/` | MIT, Project Nayuki |
| Land and coastlines (`Land.h`, `Coast.h`) | generated from Natural Earth 1:50m | public domain |

Algorithms implemented from their published descriptions (no code copied): Xiaolin Wu's anti-aliased lines.

## Online services the apps use

None of this data is in the repository: the server fetches it while the apps run, under each service's own terms.

| Source | Used for | Terms |
|---|---|---|
| Natural Earth 1:10m (rivers) | which rivers the weather map draws near your location (and the line, where OpenStreetMap has none) | public domain |
| OpenStreetMap, via OpenFreeMap tiles (rivers) | where those rivers run, fetched by setup | ODbL |
| Natural Earth 1:10m airports | the airports marked on the flight radar | public domain |
| Natural Earth 1:50m countries and seas | where the followed flight is ("Over the North Atlantic"), fetched when first needed | public domain |
| OpenStreetMap, via OpenFreeMap's OpenMapTiles vector tiles | the sea and lakes on the weather map and behind the flight radar, fetched for your location | ODbL: © OpenStreetMap contributors; tiles © OpenMapTiles, served free by OpenFreeMap |
| RainViewer | rain radar | free with attribution: "Radar data: RainViewer" |
| Open-Meteo | rain forecast (ECMWF model), the temperature outside the US, place search | CC BY 4.0: "Weather data by Open-Meteo.com" |
| National Weather Service (api.weather.gov) | US warnings and temperatures | US government work, public domain |
| Met Office Weather DataHub (optional keys, `modules/uk-metoffice/`) | UK warnings, temperatures, chance of rain | Met Office DataHub terms (Open Government Licence for most products) |
| adsb.fi, adsb.lol | aircraft positions | adsb.fi: free for personal use; adsb.lol: ODbL |
| adsbdb | airline names on the flight radar | free API |
| Jxck-S/airline-logos | airline logos on the flight radar, fetched while it runs (none are in this repository) | airline trademarks, gathered under a fair-use notice; private display |
| vradarserver standing-data | positions of airports, including one you type into the flight radar's settings | see its repository |
| FlightAware AeroAPI (optional key) | one flight's schedule, route and positions | FlightAware's terms |
| OpenStreetMap Nominatim | address search on the Setup tab (what you type is sent to it) | ODbL: © OpenStreetMap contributors; at most one search a second |
