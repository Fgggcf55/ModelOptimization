"""Per grid face: how wide is each direction, and how many cells does each take.

MoI paves every grid face on Hull4 as a one-cell-wide strip, so its cell count
is (1, n) with n along the face's long direction.  We give both directions a
count from the angle rule, which is why faces 13/14/18/19 come out 8x8 where
MoI has 1x6.  This prints the lengths next to the counts so a rule that decides
"this direction is the short one" can be checked against real numbers.
"""
import sys

sys.path.insert(0, "tests")
sys.path.insert(0, "app")

from pathlib import Path

import numpy as np

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0

# MoI 5.0 at 12 deg, per face: polygon count (all strips, so cells = polys - 1).
MOI = {
    11: 14, 12: 8, 13: 6, 14: 7, 15: 7, 16: 14, 17: 8, 18: 6, 19: 7,
    21: 18, 22: 17, 23: 15, 26: 13, 27: 15, 28: 13, 29: 18, 30: 17, 31: 7,
}

doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
policy = (ANGLE, 0.0, 35.0)
counts, estimate = C._grid_counts(faces, edges, policy, 480000, {})


def axis_lengths(surf, bounds):
    out = []
    for axis in (0, 1):
        curve, a, b = C._iso(surf, bounds, axis, 0.5)
        ts = a + (b - a) * np.linspace(0, 1, 33)
        pts = np.asarray([list(curve.Value(float(t)).Coord()) for t in ts])
        out.append(float(np.linalg.norm(np.diff(pts, axis=0), axis=1).sum()))
    return out


print("%4s %5s %5s %9s %9s %9s %9s %6s %6s" % (
    "face", "nu", "nv", "u len", "v len", "u cell", "v cell", "MoI", "u/v"))
for i, (surf, bounds, reverse, loops, sides) in enumerate(faces):
    if not sides:
        continue
    nu = sides[2]["cells"]
    nv = sides[0]["cells"]
    u_len, v_len = axis_lengths(surf, bounds)
    print("%4d %5d %5d %9.1f %9.1f %9.1f %9.1f %6s %6.2f" % (
        i + 1, nu, nv, u_len, v_len, u_len / nu, v_len / nv,
        MOI.get(i + 1, "-"), u_len / max(v_len, 1e-9)))
print("estimate %d" % estimate)
