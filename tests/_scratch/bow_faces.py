"""Which CAD faces the bow close-up actually shows."""
import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app"); sys.path.insert(0, "tests/_scratch")
import numpy as np
from pathlib import Path
from render11 import OUT, project, setup, triangles, view
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

W, H = 620, 380
zoom, off = 1.9, 0.055
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / "9.xbf")
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})
samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}

ps, _ = triangles(OUT / "base9.glb")
cam = setup(ps)
q = view(ps, cam)
x0 = q[:, 0].min()
box = (x0 + off * np.ptp(q[:, 0]), q[:, 1].mean(), zoom * 0.96 * W / np.ptp(q[:, 0]))

print("%4s %-5s %6s %8s %6s" % ("face", "route", "tris", "in view", "area"))
for i, (surf, bounds, rev, loops, sides) in enumerate(faces):
    if sides:
        p, t, n = C._grid_mesh(surf, bounds, rev, sides, samples); kind = "%dx%d" % (sides[2]["cells"], sides[0]["cells"])
    elif sides is None:
        p, t, n = C._trim_mesh(surf, bounds, rev, loops, samples); kind = "trim"
    else:
        p, t, n = C._plane_mesh(surf, rev, loops, samples)[:3]; kind = "plane"
    p = np.asarray(p, float) / 1000.0
    cen = p[t].mean(1)
    qq = view(cen, cam)
    x, y, z = project(qq, box[0], box[1], box[2], W, H)
    inside = (x >= 0) & (x < W) & (y >= 0) & (y < H)
    area = 0.0
    for tri in t:
        A, B, D = p[tri]
        area += np.linalg.norm(np.cross(B - A, D - A)) / 2
    print("%4d %-5s %6d %8d %8.2f" % (i + 1, kind, len(t), int(inside.sum()), area))
