"""Screen off: an empty black scene. The panel stays powered but every LED is dark (the board and panel still draw a little)."""

APPS = {"off": lambda: {"v": 1, "bg": "#000000", "nodes": []}}
