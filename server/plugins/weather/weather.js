"use strict";
// The weather app's data credits (its sources ask for them), under the preview while a weather app is chosen.
PixelbricksUI.onApp((app) => PixelbricksUI.$("#wx-credit").classList.toggle("hidden", app.split("/")[0] !== "weather"));
