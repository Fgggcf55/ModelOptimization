"""Per CAD face: where it sits along the hull and how many triangles it carries."""
import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app"); sys.path.insert(0, "tests/_scratch")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / "9.xbf")
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})
samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}

rows = []
for i, (surf, bounds, rev, loops, sides) in enumerate(faces):
    if sides:
        p, t, n = C._grid_mesh(surf, bounds, rev, sides, samples); kind = "%dx%d" % (sides[2]["cells"], sides[0]["cells"])
    elif sides is None:
        p, t, n = C._trim_mesh(surf, bounds, rev, loops, samples); kind = "trim"
    else:
        p, t, n = C._plane_mesh(surf, rev, loops, samples)[:3]; kind = "plane"
    p = np.asarray(p, float) / 1000.0
    cen = p[t].mean(1)
    a = 0.5 * np.linalg.norm(np.cross(p[t][:, 1] - p[t][:, 0], p[t][:, 2] - p[t][:, 0]), axis=1).sum()
    rows.append((i + 1, kind, len(t), a, np.percentile(cen[:, 2], [5, 50, 95])))
for r in sorted(rows, key=lambda r: r[4][1]):
    print("face %2d %-5s tris %4d area %6.2f  x5/50/95 %6.2f %6.2f %6.2f" % (r[0], r[1], r[2], r[3], r[4][0], r[4][1], r[4][2]))
