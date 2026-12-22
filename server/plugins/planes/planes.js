"use strict";
// The planes app's data credits (its sources ask for them), under the preview while it is chosen.
PixelbricksUI.onApp((app) => PixelbricksUI.$("#pl-credit").classList.toggle("hidden", app !== "planes"));
