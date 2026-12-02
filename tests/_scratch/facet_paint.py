"""Paint each triangle by how far its own plane sits from the surface it stands on.

    python tests/_scratch/facet_paint.py <tag> <zoom> <offset> a.glb b.glb ...

Blue is on the surface, red is 25 deg off, and the share of area over 10 deg is
printed, so a change to the triangulation can be seen and not just counted.
"""
import sys
sys.path.insert(0, "tests/_scratch")
import numpy as np
from pathlib import Path

from render11 import OUT, accessor, node_matrix, project, raster, read_glb, setup, triangles, view, write_png

W, H = 620, 380


def load(path):
    js, blob = read_glb(Path(path))
    P, N, T = [], [], []
    base = 0
    for node in js.get("nodes", []):
        if "mesh" not in node:
            continue
        m = node_matrix(node)
        for prim in js["meshes"][node["mesh"]]["primitives"]:
            p = accessor(js, blob, prim["attributes"]["POSITION"]).astype(np.float64)
            p = p @ m[:3, :3].T + m[:3, 3]
            n = accessor(js, blob, prim["attributes"]["NORMAL"]).astype(np.float64)
            n = n @ np.linalg.inv(m[:3, :3]).T
            n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-15)
            t = accessor(js, blob, prim["indices"]).reshape(-1, 3).astype(np.int64) + base
            P.append(p); N.append(n); T.append(t)
            base += len(p)
    P = np.vstack(P); N = np.vstack(N); T = np.vstack(T)
    key = np.round(P, 6)
    _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    P = P[first]; N = N[first]
    T = inv.ravel()[T.reshape(-1)].reshape(-1, 3)
    return P, N, T


def angle(P, N, T):
    A, B, C = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]
    fn = np.cross(B - A, C - A)
    fn /= np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-15)
    vn = N[T].sum(1)
    vn /= np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-15)
    ang = np.degrees(np.arccos(np.clip(np.abs((fn * vn).sum(1)), -1, 1)))
    area = np.linalg.norm(np.cross(B - A, C - A), axis=1) / 2
    return ang, area


def colours(ang):
    """Cool-to-warm ramp, 0 deg to 25 deg."""
    t = np.clip(ang / 25.0, 0, 1)[:, None]
    cold = np.array([0.30, 0.42, 0.72])
    mid = np.array([0.95, 0.93, 0.86])
    hot = np.array([0.78, 0.16, 0.16])
    return np.where(t < 0.5, cold + (mid - cold) * (t / 0.5), mid + (hot - mid) * ((t - 0.5) / 0.5))


tag = sys.argv[1]
zoom = float(sys.argv[2])
off = float(sys.argv[3])
files = sys.argv[4:]

ps, _ = triangles(OUT / "base9.glb")
cam = setup(ps)
q = view(ps, cam)
x0 = q[:, 0].min()
box = (x0 + off * np.ptp(q[:, 0]), q[:, 1].mean(), zoom * 0.96 * W / np.ptp(q[:, 0]))

rows = []
for path in files:
    P, N, T = load(path)
    ang, area = angle(P, N, T)
    print("%-22s tris %5d  p90 %.1f  p99 %.1f  >10 deg %.1f%%"
          % (Path(path).name, len(T), *np.percentile(ang, [90, 99]),
             100.0 * area[ang > 10].sum() / area.sum()))
    ss = 2
    Wp, Hp = W * ss, H * ss
    qq = view(P, cam)
    x, y, z = project(qq, box[0], box[1], box[2] * ss, Wp, Hp)
    zbuf = np.full((Hp, Wp), -1e30, np.float32)
    cbuf = np.empty((Hp, Wp, 3), np.float32)
    cbuf[:] = np.array([0.980, 0.984, 0.990], np.float32)
    raster(x, y, z, T, colours(ang), Wp, Hp, zbuf, cbuf)
    rows.append(cbuf.reshape(H, ss, W, ss, 3).mean(axis=(1, 3)))

gap = np.ones((8, W, 3), np.float32) * np.array([0.84, 0.86, 0.90], np.float32)
sheet = rows[0]
for row in rows[1:]:
    sheet = np.concatenate([sheet, gap, row], axis=0)
write_png(OUT / (tag + ".png"), sheet)
print("wrote", OUT / (tag + ".png"))
