"""Can the band paving reproduce MoI's one-row layout on the grid faces?

Faces 23/26/27/28 are one row of columns in MoI (15 polygons / 55 triangles and 13 /
39), but our grid path gives them three rows and half the columns.  Before writing a
selection rule, this checks the *ceiling*: pave each of them with `_band_mesh` at MoI's
own column count and see whether the triangles land and the vertices stay on the
surface.  If that works, the only open question left is the column law.

    python tests/_scratch/_band_oracle.py [def] [angle]
"""
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.gp import gp_Pnt

from forgebridge import cad_cells as C, cad_source

DEF = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
# MoI's column counts, from the polygon/triangle counts (round 151).
TARGET = {23: 28, 26: 19, 27: 28, 28: 19}

_, label = cad_source.read_definition(STORE / ("%d.xbf" % DEF))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
classes = {}
faces, edges = C._faces(shape, tolerant=True, classes=classes)
extras = {}
counts, _estimate = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, extras)
samples = {k: C._edge_samples(edges.FindKey(k), n, extras.get(k)) for k, n in counts.items()}

for face, cells in TARGET.items():
    index = face - 1
    surf, bounds, reverse, loops, sides = faces[index]
    # The columns run across u (axis 0), the row spans v.
    try:
        p, t, n, row_counts = C._band_mesh(surf, bounds, reverse, loops, samples,
                                           classes.get(index) or {}, 0, cells)
    except Exception as exc:
        print("face %2d refused: %s: %s" % (face, type(exc).__name__, exc))
        continue
    P = np.asarray(p, float)
    T = np.asarray(t)
    worst = 0.0
    for point in P:
        best = 1e9
        for other, _b, _r, _l, _s in [faces[index]]:
            if isinstance(other, BRepAdaptor_Surface):
                projection = GeomAPI_ProjectPointOnSurf(
                    gp_Pnt(*point), other.Surface().Surface())
                if projection.NbPoints():
                    best = min(best, projection.LowerDistance())
            else:
                best = min(best, abs(other.Distance(gp_Pnt(*point))))
        worst = max(worst, best)
    print("face %2d cells %2d -> %4d triangles (rows %d), max off-surface %.4f mm"
          % (face, cells, len(T), len(row_counts), worst))
