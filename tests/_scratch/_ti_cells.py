"""Which ti is which face, and what does each direction's count read?

    python tests/_scratch/_ti_cells.py [def] [angle]

Prints, per face index used by `_grid_counts`, the settled cell counts and the
u/v extents in millimetres, so a report's "face N" can be tied back to the
topology order the counters actually walk.
"""
import sys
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
extras = {}
counts, est = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, extras)

print("faces=%d" % len(faces))
for ti, (surf, bounds, rev, loops, sides) in enumerate(faces):
    if not sides:
        print("%2d  %-6s loops=%d" % (ti, "trim" if sides is None else "plane", len(loops)))
        continue
    u = 0.0
    v = 0.0
    for frac, axis in ((0.5, 0), (0.5, 1)):
        curve, a, b = C._iso(surf, bounds, axis, frac)
        ts = np.linspace(a, b, 401)
        p = np.array([list(curve.Value(float(t)).Coord()) for t in ts])
        L = float(np.linalg.norm(np.diff(p, axis=0), axis=1).sum())
        if axis == 0:
            u = L
        else:
            v = L
    print("%2d  %dx%d  u=%8.1f mm  v=%8.1f mm  u=%.4f..%.4f v=%.4f..%.4f"
          % (ti, sides[2]["cells"], sides[0]["cells"], u, v,
             bounds[0], bounds[1], bounds[2], bounds[3]))
