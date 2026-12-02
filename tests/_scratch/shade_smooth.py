"""Bow comparison shaded from the *vertex* normals both files carry.

render11.shade() uses each triangle's own plane, which on a 452 mm wide strip
turns curvature into a herringbone that no viewer would show: both our GLB and
MoI's OBJ write a normal per vertex, and that is what the surface looks like.

    python tests/_scratch/shade_smooth.py [tag] [zoom] [offset]
"""
import sys
import os
sys.path.insert(0, "tests/_scratch")
import numpy as np
from pathlib import Path

from render11 import OUT, accessor, node_matrix, project, raster, read_glb, setup, triangles, view, write_png

W, H = 620, 380


def read_glb_smooth(path):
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
            P.append(p)
            N.append(n)
            T.append(t)
            base += len(p)
    return np.vstack(P), np.vstack(N), np.vstack(T)


def read_obj_smooth(path):
    P, N, F = [], [], []
    for line in open(path, encoding="utf-8", errors="ignore"):
        if line.startswith("v "):
            P.append([float(x) for x in line.split()[1:4]])
        elif line.startswith("vn "):
            N.append([float(x) for x in line.split()[1:4]])
        elif line.startswith("f "):
            F.append([tuple(t.split("/")) for t in line.split()[1:]])
    P = np.array(P) / 1000.0
    N = np.array(N)
    # MoI writes (x, y, z) with the hull along y and up along -z.
    swap = lambda a: np.stack([a[:, 0], -a[:, 2], a[:, 1]], axis=1)
    P = swap(P)
    N = swap(N)
    N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-15)
    T = []
    for f in F:
        idx = [int(t[0]) - 1 for t in f]
        for k in range(1, len(idx) - 1):
            T.append((idx[0], idx[k], idx[k + 1]))
    return P, N, np.array(T)


def smooth(pts, nrm, tris, rot):
    """Shade with the mean of the three corner normals, as a viewer would."""
    cn = nrm[tris].sum(1)
    cn /= np.maximum(np.linalg.norm(cn, axis=1, keepdims=True), 1e-15)
    nv = cn @ rot.T
    L = np.array([-0.30, 0.45, 0.84])
    L /= np.linalg.norm(L)
    lam = np.clip(np.abs(nv @ L), 0, 1)
    base = np.array([0.545, 0.608, 0.700])
    return np.clip(base[None, :] * (0.50 + 0.50 * lam)[:, None], 0, 1)


def draw(p, n, t, cam, box, wire):
    ss = 2
    Wp, Hp = W * ss, H * ss
    q = view(p, cam)
    x, y, z = project(q, box[0], box[1], box[2] * ss, Wp, Hp)
    cols = smooth(p, n, t, cam[2])
    zbuf = np.full((Hp, Wp), -1e30, np.float32)
    cbuf = np.empty((Hp, Wp, 3), np.float32)
    cbuf[:] = np.array([0.980, 0.984, 0.990], np.float32)
    raster(x, y, z, t, cols, Wp, Hp, zbuf, cbuf)
    if wire:
        from render11 import draw_edges
        e = np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]])
        e = np.sort(e, axis=1)
        key = e[:, 0].astype(np.int64) * len(p) + e[:, 1]
        uniq, inv, cnt = np.unique(key, return_inverse=True, return_counts=True)
        strong = (cnt == 1)[inv]
        p2 = np.stack([x, y, z], 1)
        draw_edges(p2, e, strong, Wp, Hp, zbuf, cbuf, -1, width=1)
    return cbuf.reshape(H, ss, W, ss, 3).mean(axis=(1, 3))


tag = sys.argv[1] if len(sys.argv) > 1 else "smooth_bow"
zoom = float(sys.argv[2]) if len(sys.argv) > 2 else 1.9
off = float(sys.argv[3]) if len(sys.argv) > 3 else 0.055
# Extra GLBs come in as name=path pairs and are stacked above MoI, so a change
# can be shown as before / after / reference in one figure.
extra = [a.split("=", 1) for a in sys.argv[4:] if "=" in a]

ps, _, _ = read_glb_smooth(OUT / "base9.glb")
ours = read_glb_smooth(Path(os.environ.get("FB_OURS", OUT / "var9_ngons.glb")))
moi = read_obj_smooth("D:/moi_capture/_oracle/hull4_moi.obj")
cam = setup(ps)
q = view(ps, cam)
x0 = q[:, 0].min()
box = (x0 + off * np.ptp(q[:, 0]), q[:, 1].mean(), zoom * 0.96 * W / np.ptp(q[:, 0]))

rows = [draw(*read_glb_smooth(Path(p)), cam, box, True) for _, p in extra]
rows.append(draw(*ours, cam, box, True))
rows.append(draw(*moi, cam, box, True))
gap = np.ones((8, W, 3), np.float32) * np.array([0.84, 0.86, 0.90], np.float32)
sheet = rows[0]
for row in rows[1:]:
    sheet = np.concatenate([sheet, gap, row], axis=0)
write_png(OUT / (tag + ".png"), sheet)
print("wrote", OUT / (tag + ".png"))
