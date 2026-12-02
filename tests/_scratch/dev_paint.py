"""Paint every triangle by how far its middle sits from the CAD surface, in mm.

    python tests/_scratch/dev_paint.py <tag> <zoom> <offset> [def]

The tint is distance, not angle: a triangle can be 15 deg tilted and still be a
good approximation when its corners are on the surface and it is thin, and it can
be perfectly parallel to the surface and still float 100 mm above it if the whole
patch is offset.  Distance is what a tessellation is graded on, so this is the
figure that says where the mesh actually misses the part.
"""
import sys
sys.path.insert(0, "tests")
sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")
import numpy as np
from pathlib import Path

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from mesh_io import read_glb_smooth
from render11 import OUT, draw_edges, project, raster, setup, view, write_png

W, H = 620, 380
tag = sys.argv[1] if len(sys.argv) > 1 else "dev"
zoom = float(sys.argv[2]) if len(sys.argv) > 2 else 1.0
off = float(sys.argv[3]) if len(sys.argv) > 3 else 0.0
IDENT = int(sys.argv[4]) if len(sys.argv) > 4 else 9
ANGLE = float(sys.argv[5]) if len(sys.argv) > 5 else 12.0
SCALE = 40.0

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, {})
samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}

allp, allt, alld, allarea = [], [], [], []
base = 0
for i, (surf, bounds, rev, loops, sides) in enumerate(faces):
    if sides:
        p, t, n = C._grid_mesh(surf, bounds, rev, sides, samples)
    elif sides is None:
        p, t, n = C._trim_mesh(surf, bounds, rev, loops, samples)
    else:
        p, t, n = C._plane_mesh(surf, rev, loops, samples)[:3]
    p = np.asarray(p, float)
    t = np.asarray(t).reshape(-1, 3)
    if not len(t):
        continue
    A = p[t]
    area = 0.5 * np.linalg.norm(np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]), axis=1)
    gap = np.array([C._nearest_uv(surf, m)[2] if C._nearest_uv(surf, m) else 0.0
                    for m in A.mean(1)])
    allp.append(p / 1000.0)
    allt.append(t + base)
    alld.append(gap)
    allarea.append(area / 1e6)
    base += len(p)
P = np.vstack(allp)
T = np.vstack(allt)
gap = np.concatenate(alld)
area = np.concatenate(allarea)
print("tris %d  gap p50 %.2f p90 %.2f p99 %.2f max %.2f mm  over 5 mm: %.1f%% of area"
      % (len(T), *np.percentile(gap, [50, 90, 99, 100]),
         100.0 * area[gap > 5].sum() / area.sum()))

t = np.clip(gap / SCALE, 0, 1)[:, None]
cold = np.array([0.30, 0.42, 0.72])
mid = np.array([0.96, 0.94, 0.88])
hot = np.array([0.80, 0.14, 0.12])
cols = np.where(t < 0.5, cold + (mid - cold) * (t / 0.5), mid + (hot - mid) * ((t - 0.5) / 0.5))

ps, _, _ = read_glb_smooth(OUT / "base9.glb")
cam = setup(ps)
# Frame on the mesh being painted, not on the reference file: the two disagree
# once a face mesh is built in a different unit, and a figure that crops half the
# hull is worse than no figure.
q = view(P, cam)
# project() puts the box's X0 at the middle of the frame, not at its left edge.
mid = 0.5 * (q[:, 0].min() + q[:, 0].max())
box = (mid + off * np.ptp(q[:, 0]), 0.5 * (q[:, 1].min() + q[:, 1].max()),
       zoom * 0.96 * W / np.ptp(q[:, 0]))
ss = 2
Wp, Hp = W * ss, H * ss
qq = view(P, cam)
x, y, z = project(qq, box[0], box[1], box[2] * ss, Wp, Hp)
zbuf = np.full((Hp, Wp), -1e30, np.float32)
cbuf = np.empty((Hp, Wp, 3), np.float32)
cbuf[:] = np.array([0.980, 0.984, 0.990], np.float32)
raster(x, y, z, T, cols, Wp, Hp, zbuf, cbuf)
e = np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]])
e = np.sort(e, axis=1)
key = e[:, 0].astype(np.int64) * len(P) + e[:, 1]
_, inv, cnt = np.unique(key, return_inverse=True, return_counts=True)
strong = (cnt == 1)[inv]
draw_edges(np.stack([x, y, z], 1), e, strong, Wp, Hp, zbuf, cbuf, -1, width=1)
img = cbuf.reshape(H, ss, W, ss, 3).mean(axis=(1, 3))
write_png(OUT / (tag + ".png"), img)
print("wrote", OUT / (tag + ".png"), "scale 0..%.0f mm" % SCALE)
