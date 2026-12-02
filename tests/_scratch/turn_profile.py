"""Turn along each axis of one face, to see which direction actually curves."""
import sys
sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np
from pathlib import Path

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
ident, angle = 9, 12.0
want = [int(x) for x in sys.argv[1].split(",")]
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % ident))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)

for i, (surf, bounds, reverse, loops, sides) in enumerate(faces):
    if i + 1 not in want:
        continue
    print("face %d  bounds %s  reverse %s" % (i + 1, np.round(bounds, 3), reverse))
    for axis in (0, 1):
        for frac in (0.0, 0.5, 1.0):
            curve, a, b = C._iso(surf, bounds, axis, frac)
            row = []
            for n in (1, 2, 3, 4, 6, 8, 12, 16, 24):
                ts = C._parameters(curve, n, a, b)
                other = bounds[(1 - axis) * 2:(1 - axis) * 2 + 2]
                fixed = np.full_like(ts, other[0] + frac * (other[1] - other[0]))
                pts, nrm, guessed, speed = C._surface_points(
                    surf, ts if axis == 0 else fixed, fixed if axis == 0 else ts,
                    False, report=True)
                step = np.rad2deg(C._turn(nrm))
                row.append("%d:%.0f/%.1f" % (n, step.max(), step.mean()))
            length = float(np.linalg.norm(np.diff(pts, axis=0), axis=1).sum())
            print("  axis %d frac %.1f  along %.0f mm  %s" % (axis, frac, length, " ".join(row)))
