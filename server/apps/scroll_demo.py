"""Scrolling text modes for text wider than its box: bounce, jump and loop, with pauses. Copy lines from here."""
LONG = "The quick brown fox jumps over the lazy dog"


def scroll():
    def row(id_, y, label, **props):
        return [
            {"id": id_ + ".label", "type": "text", "x": 0, "y": y, "font": "tiny", "text": label, "color": "#6e4100"},
            {"id": id_, "type": "text", "x": 0, "y": y + 6, "w": 128, "font": "small", "text": LONG, "color": "#ff9600",
             "overflow": "scroll", **props},
        ]
    nodes = []
    nodes += row("bounce", 0, "bounce: to the end, pause, back, pause", mode="bounce", speed_px_s=12, pause_ms=1000)
    nodes += row("jump", 16, "jump: to the end, pause, snap back", mode="jump", speed_px_s=12, pause_ms=800, pause_end_ms=1500)
    nodes += row("loop", 32, "loop: continuous with a gap and start pause", mode="loop", speed_px_s=12, gap=24, pause_ms=1000)
    nodes += [{"id": "clip", "type": "text", "x": 0, "y": 48, "font": "tiny", "text": "overflow clip: stays put", "color": "#6e4100"},
              {"id": "clipped", "type": "text", "x": 0, "y": 54, "w": 128, "font": "small", "text": LONG, "color": "#ff9600",
               "overflow": "clip"}]
    return {"v": 1, "bg": "#000000", "nodes": nodes}


APPS = {"demo/scroll": scroll}
