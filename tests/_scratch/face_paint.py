"""Paint every CAD face in its own colour, so a seam or a bad patch is obvious."""
import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app"); sys.path.insert(0, "tests/_scratch")
import numpy as np
from pathlib import Path
from render11 import OUT, project, raster, setup, triangles, view, write_png, outline
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

W, H = 620, 380
zoom = float(sys.argv[1]) if len(sys.argv) > 1 else 1.9
off = float(sys.argv[2]) if len(sys.argv) > 2 else 0.055
tag = sys.argv[3] if len(sys.argv) > 3 else "faces"

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / "9.xbf")
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})
samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}

rng = np.random.default_rng(7)
allp, allt, cols = [], [], []
base = 0
for i, (surf, bounds, rev, loops, sides) in enumerate(faces):
    if sides:
        p, t, n = C._grid_mesh(surf, bounds, rev, sides, samples)
    elif sides is None:
        p, t, n = C._trim_mesh(surf, bounds, rev, loops, samples)
    else:
        p, t, n = C._plane_mesh(surf, rev, loops, samples)[:3]
    p = np.asarray(p, float) / 1000.0          # mm -> m, as the GLB is
    allp.append(p)
    allt.append(np.asarray(t) + base)
    cols.append(np.repeat(rng.uniform(0.15, 0.95, 3)[None, :], len(t), axis=0))
    base += len(p)
P = np.vstack(allp); T = np.vstack(allt); CO = np.vstack(cols)
print("faces %d tris %d" % (len(faces), len(T)))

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
cbuf[:] = np.array([0.98, 0.984, 0.99], np.float32)
raster(x, y, z, T, CO, Wp, Hp, zbuf, cbuf)
img = cbuf.reshape(H, ss, W, ss, 3).mean(axis=(1, 3))
write_png(OUT / (tag + ".png"), img)
print("wrote", OUT / (tag + ".png"))
