"""The flight app's controls (under the preview when it is chosen): follow a flight (POST /api/flight {"ident":
"UA123"}: the panel switches to the flight app) or stop (DELETE: the panel goes back to what it showed before)."""
import flight_tracker as tracker
import pixelbricks
from pixelbricks import HttpError, Route


def summary(req):
    return tracker.summary()


def write(req):
    try:
        if req.method == "DELETE":
            tracker.stop()
            out, note = tracker.summary(), "Flight tracking stopped"
        else:
            out = tracker.start(str(req.json().get("ident", "")))
            note = f"Tracking {out['tracking']} ({out['route']})"
    except ValueError as e:
        raise HttpError(404, str(e))
    except LookupError as e:
        raise HttpError(503, str(e))
    pixelbricks.invalidate("flight")
    pixelbricks.log_event(note)
    return out


ROUTES = [
    Route("GET", r"^/api/flight$", summary),
    Route("POST", r"^/api/flight$", write),
    Route("DELETE", r"^/api/flight$", write),
]
