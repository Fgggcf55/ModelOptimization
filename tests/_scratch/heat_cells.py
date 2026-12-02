"""Paint every cell by how far its own plane sits from the surface it stands on.

Built from the same face meshes the pipeline emits, so the normals are the
surface's own (a GLB carries smoothed vertex normals, which turn every crease
into a 45 deg reading and say nothing about the triangulation).

    python tests/_scratch/heat_cells.py <tag> <zoom> <offset> <angle> [def]
"""
import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app"); sys.path.insert(0, "tests/_scratch")
import numpy as np
from pathlib import Path
from render11 import OUT, project, raster, setup, triangles, view, write_png
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

W, H = 620, 380
tag = sys.argv[1] if len(sys.argv) > 1 else "heat"
zoom = float(sys.argv[2]) if len(sys.argv) > 2 else 1.9
off = float(sys.argv[3]) if len(sys.argv) > 3 else 0.055
ANGLE = float(sys.argv[4]) if len(sys.argv) > 4 else 12.0
IDENT = int(sys.argv[5]) if len(sys.argv) > 5 else 9

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, {})
samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}

allp, allt, allc, allang, allarea = [], [], [], [], []
base = 0
for i, (surf, bounds, rev, loops, sides) in enumerate(faces):
    if sides:
        p, t, n = C._grid_mesh(surf, bounds, rev, sides, samples)
    elif sides is None:
        p, t, n = C._trim_mesh(surf, bounds, rev, loops, samples)
    else:
        p, t, n = C._plane_mesh(surf, rev, loops, samples)[:3]
    p = np.asarray(p, float) / 1000.0
    t = np.asarray(t)
    A, B, D = p[t[:, 0]], p[t[:, 1]], p[t[:, 2]]
    fn = np.cross(B - A, D - A)
    area = np.linalg.norm(fn, axis=1) / 2
    fn /= np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-15)
    vn = n[t].sum(1)
    vn /= np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-15)
    ang = np.degrees(np.arccos(np.clip(np.abs((fn * vn).sum(1)), -1, 1)))
    allp.append(p); allt.append(t + base)
    allang.append(ang); allarea.append(area)
    base += len(p)
P = np.vstack(allp); T = np.vstack(allt)
ang = np.concatenate(allang); area = np.concatenate(allarea)
print("tris %d  p50 %.1f p90 %.1f p99 %.1f  >10 deg %.1f%% of area"
      % (len(T), *np.percentile(ang, [50, 90, 99]), 100.0 * area[ang > 10].sum() / area.sum()))

t = np.clip(ang / 25.0, 0, 1)[:, None]
cold = np.array([0.28, 0.40, 0.70]); mid = np.array([0.96, 0.94, 0.88]); hot = np.array([0.80, 0.14, 0.12])
cols = np.where(t < 0.5, cold + (mid - cold) * (t / 0.5), mid + (hot - mid) * ((t - 0.5) / 0.5))

ps, _ = triangles(OUT / "base9.glb")
cam = setup(ps)
q = view(ps, cam)
x0 = q[:, 0].min()
box = (x0 + off * np.ptp(q[:, 0]), q[:, 1].mean(), zoom * 0.96 * W / np.ptp(q[:, 0]))
ss = 2
Wp, Hp = W * ss, H * ss
qq = view(P, cam)
x, y, z = project(qq, box[0], box[1], box[2] * ss, Wp, Hp)
zbuf = np.full((Hp, Wp), -1e30, np.float32)
cbuf = np.empty((Hp, Wp, 3), np.float32)
cbuf[:] = np.array([0.980, 0.984, 0.990], np.float32)
raster(x, y, z, T, cols, Wp, Hp, zbuf, cbuf)
from render11 import draw_edges
e = np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]])
e = np.sort(e, axis=1)
key = e[:, 0].astype(np.int64) * len(P) + e[:, 1]
uniq, inv, cnt = np.unique(key, return_inverse=True, return_counts=True)
strong = (cnt == 1)[inv]
p2 = np.stack([x, y, z], 1)
draw_edges(p2, e, strong, Wp, Hp, zbuf, cbuf, -1, width=1)
img = cbuf.reshape(H, ss, W, ss, 3).mean(axis=(1, 3))
write_png(OUT / (tag + ".png"), img)
print("wrote", OUT / (tag + ".png"))
