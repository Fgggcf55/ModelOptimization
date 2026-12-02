"""Per CAD face: our cell size against MoI's, and where the face sits on the hull.

    python tests/_scratch/cell_size.py [def] [angle]

The count ratio alone is misleading: a face covered by a few long strips and a
face covered by the same number of square cells read as the same count.  This
puts the two sizes side by side, in millimetres, so a face whose cells are three
times too long shows up as such.
"""
import json, sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, {})
samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}
moi = json.loads(Path("tests/_scratch/_out/moi_face_stats.json").read_text())

print("%4s %-6s %5s %5s %8s %8s %7s %7s"
      % ("face", "kind", "ours", "MoI", "ourSide", "moiSide", "ratio", "z mid"))
rows = []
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
    m = moi.get(str(i + 1), {"n": 0, "area": 0.0})
    ours_side = 1000.0 * np.sqrt(area / max(cells, 1))
    moi_side = 1000.0 * np.sqrt(m["area"] / 1e6 / max(m["n"], 1))
    rows.append((i + 1, kind, cells, m["n"], ours_side, moi_side,
                 ours_side / max(moi_side, 1e-9), float(np.median(A[:, :, 2]))))
for r in rows:
    print("%4d %-6s %5.0f %5d %8.0f %8.0f %7.2f %7.2f"
          % (r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7]))
tot = sum(r[2] for r in rows); tmo = sum(r[3] for r in rows)
print("cells %.0f  MoI %d  ratio %.2f" % (tot, tmo, tot / max(tmo, 1)))
w = [r for r in rows if r[5] > 60]
print("side ratio: median %.2f  min %.2f  max %.2f"
      % (np.median([r[6] for r in w]), min(r[6] for r in w), max(r[6] for r in w)))
