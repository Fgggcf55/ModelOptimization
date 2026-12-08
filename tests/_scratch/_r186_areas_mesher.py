"""Round 186: per-face area on the *mesher* path, to compare with the product chain.

`deviation.py` builds each face with `_grid_mesh` / `_trim_mesh` / `_plane_mesh` and
computes that face's area, but only prints deviations.  The product chain now differs
from it by ~0.4 m^2 on faces the strip/band path touches, and the total is what gate 2
reads, so this prints the per-face areas with no projection work (fast).

    python tests/_scratch/_r186_areas_mesher.py [def] [angle]
"""
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")

import numpy as np
from OCP.XCAFDoc import XCAFDoc_ShapeTool

from forgebridge import cad_cells as C, cad_source

DEF = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")

_, label = cad_source.read_definition(STORE / ("%d.xbf" % DEF))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
extras = {}
counts, _est = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, extras)
samples = {k: C._edge_samples(edges.FindKey(k), n, extras.get(k)) for k, n in counts.items()}

total = 0.0
for i, (surf, bounds, rev, loops, sides) in enumerate(faces):
    if sides:
        p, t, _n = C._grid_mesh(surf, bounds, rev, sides, samples)
        kind = "%dx%d" % (sides[2]["cells"], sides[0]["cells"])
    elif sides is None:
        p, t, _n = C._trim_mesh(surf, bounds, rev, loops, samples, ANGLE)
        kind = "trim"
    else:
        p, t, _n = C._plane_mesh(surf, rev, loops, samples)[:3]
        kind = "plane"
    A = np.asarray(p, float)[np.asarray(t)]
    area = 0.5 * np.linalg.norm(
        np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]), axis=1).sum() / 1e6
    total += area
    print("face %2d  %-6s %4d tris  %8.3f m2" % (i + 1, kind, len(t), area))
print("total %.3f m2" % total)
