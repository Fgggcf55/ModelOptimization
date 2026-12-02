"""Per CAD face: our cell count, cell area, extent, and mean cell side."""
import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app"); sys.path.insert(0, "tests/_scratch")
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

print("%4s %-6s %6s %8s %7s %7s %8s" % ("face", "kind", "cells", "area m2", "cellA", "side", "extent"))
tot_c = tot_a = 0
for i, (surf, bounds, rev, loops, sides) in enumerate(faces):
    if sides:
        p, t, n = C._grid_mesh(surf, bounds, rev, sides, samples)
        kind = "%dx%d" % (sides[2]["cells"], sides[0]["cells"])
        cells = sides[2]["cells"] * sides[0]["cells"]
    elif sides is None:
        p, t, n = C._trim_mesh(surf, bounds, rev, loops, samples)
        kind, cells = "trim", len(t) / 2.0
    else:
        p, t, n = C._plane_mesh(surf, rev, loops, samples)[:3]
        kind, cells = "plane", len(t) / 2.0
    p = np.asarray(p, float) / 1000.0
    A = p[t]
    area = 0.5 * np.linalg.norm(np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]), axis=1).sum()
    ext = np.ptp(p, axis=0)
    tot_c += cells; tot_a += area
    print("%4d %-6s %6.0f %8.3f %7.4f %7.3f  %s"
          % (i + 1, kind, cells, area, area / max(cells, 1), np.sqrt(area / max(cells, 1)),
             np.round(ext, 2)))
print("total cells %.0f  area %.3f  mean cell area %.4f  mean side %.3f m"
      % (tot_c, tot_a, tot_a / tot_c, np.sqrt(tot_a / tot_c)))
