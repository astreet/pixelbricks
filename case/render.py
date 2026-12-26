"""Tiny z-buffer renderer for checking the case geometry (orthographic, flat shaded). Used by case.py for previews."""
import numpy as np


def _rot(elev, azim):
    a, e = np.radians(azim), np.radians(elev)
    rz = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]])
    rx = np.array([[1, 0, 0], [0, np.cos(e), -np.sin(e)], [0, np.sin(e), np.cos(e)]])
    return rx @ rz


def render(parts, path, elev=35, azim=-60, size=(1100, 750), title=""):
    """parts: [(Manifold, '#rrggbb')]. Camera looks down -z' after rotating the world by azim about z then elev about x."""
    from PIL import Image, ImageDraw
    import matplotlib.colors as mc
    R = _rot(90 - elev, azim)
    tris, cols = [], []
    for m, c in parts:
        mesh = m.to_mesh()
        v = np.asarray(mesh.vert_properties)[:, :3] @ R.T
        t = v[np.asarray(mesh.tri_verts)]
        tris.append(t)
        cols.append(np.tile(mc.to_rgb(c), (len(t), 1)))
    tri, col = np.concatenate(tris), np.concatenate(cols)
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    light = np.array([-0.35, 0.45, 0.82]); light /= np.linalg.norm(light)
    shade = 0.35 + 0.65 * np.abs(n @ light)
    W, Hh = size
    lo, hi = tri.reshape(-1, 3).min(0), tri.reshape(-1, 3).max(0)
    s = 0.92 * min(W / (hi[0] - lo[0]), Hh / (hi[1] - lo[1]))
    px = (tri[:, :, 0] - (lo[0] + hi[0]) / 2) * s + W / 2
    py = Hh / 2 - (tri[:, :, 1] - (lo[1] + hi[1]) / 2) * s
    pz = tri[:, :, 2]
    zbuf = np.full((Hh, W), -np.inf)
    img = np.ones((Hh, W, 3))
    for i in range(len(tri)):
        x, y, z = px[i], py[i], pz[i]
        x0, x1 = max(int(x.min()), 0), min(int(x.max()) + 1, W)
        y0, y1 = max(int(y.min()), 0), min(int(y.max()) + 1, Hh)
        if x0 >= x1 or y0 >= y1:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
        d = (y[1] - y[2]) * (x[0] - x[2]) + (x[2] - x[1]) * (y[0] - y[2])
        if abs(d) < 1e-9:
            continue
        a = ((y[1] - y[2]) * (gx - x[2]) + (x[2] - x[1]) * (gy - y[2])) / d
        b = ((y[2] - y[0]) * (gx - x[2]) + (x[0] - x[2]) * (gy - y[2])) / d
        c = 1 - a - b
        inside = (a >= -1e-6) & (b >= -1e-6) & (c >= -1e-6)
        zz = a * z[0] + b * z[1] + c * z[2]
        sub = zbuf[y0:y1, x0:x1]
        win = inside & (zz > sub)
        sub[win] = zz[win]
        img[y0:y1, x0:x1][win] = col[i] * shade[i]
    im = Image.fromarray((img * 255).astype(np.uint8))
    if title:
        ImageDraw.Draw(im).text((10, 10), title, fill=(0, 0, 0))
    im.save(path)
