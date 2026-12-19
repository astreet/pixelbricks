"""The panel's image assets: LWI1 blobs under assets/lwi/, fetched by the panel as /asset/<id> for `image` nodes (see
firmware/lib/scene/Assets.h for the format). Apps write their own files here (weather's radar frames, a photo) and refer
to them by id, e.g. "wx/radar"."""
import re

import config

DIR = config.ROOT / "assets" / "lwi"


def asset_path(asset_id):
    """File for an asset id like 'wx/radar' under assets/lwi/, or None if the id is not safe or the file is missing."""
    if not re.match(r"^[A-Za-z0-9_-]+(/[A-Za-z0-9_-]+)*$", asset_id or ""):
        return None
    p = (DIR / f"{asset_id}.lwi").resolve()
    return p if DIR.resolve() in p.parents and p.is_file() else None
