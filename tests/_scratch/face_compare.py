"""Our cell count against MoI's polygon count, face by face.

    python tests/_scratch/face_compare.py [def] [angle]

MoI's export keeps n-gons, so its polygon count is the honest counterpart of our
cell count; a triangle count hides the difference because MoI turns one hexagon
into four triangles.  The per-face ratio is what a change has to move.
"""
import json, os, sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
STORES = {9: "USSnathonjames01assem.glb.cad"}
STORE = Path("tests/runs/hull4/out") / STORES[IDENT]
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, {})
samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}
moi = json.loads(Path("tests/_scratch/_out/moi_face_counts.json").read_text())

print("%4s %-6s %6s %6s %7s %8s" % ("face", "kind", "ours", "MoI", "ratio", "cellA m2"))
tot = tot_moi = 0
for i, (surf, bounds, rev, loops, sides) in enumerate(faces):
    if sides:
        p, t, n = C._grid_mesh(surf, bounds, rev, sides, samples)
        cells, kind = sides[2]["cells"] * sides[0]["cells"], "%dx%d" % (sides[2]["cells"], sides[0]["cells"])
    elif sides is None:
        p, t, n = C._trim_mesh(surf, bounds, rev, loops, samples)
        cells, kind = len(t) / 2.0, "trim"
    else:
        p, t, n = C._plane_mesh(surf, rev, loops, samples)[:3]
        cells, kind = len(t) / 2.0, "plane"
    p = np.asarray(p, float) / 1000.0
    A = p[t]
    area = 0.5 * np.linalg.norm(np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]), axis=1).sum()
    m = moi.get(str(i + 1), 0)
    tot += cells; tot_moi += m
    print("%4d %-6s %6.0f %6d %7.2f %8.4f" % (i + 1, kind, cells, m, cells / max(m, 1), area / max(cells, 1)))
print("total %4.0f  MoI %4d  ratio %.2f  tris %d" % (tot, tot_moi, tot / max(tot_moi, 1), len(t)))
