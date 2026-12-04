"""Is the base grid ``ceil(L / 125)`` rather than ``_axis_count``'s angle answer?

Section 155.4 read MoI's column widths off the output and concluded that the
base grid is an equal division whose count is ``ceil(L / 125)`` -- the same
125 mm the driver's ``MaxEdgeLength`` pins (``_EDGE_STEP``'s comment, section
118.3).  Section 155.5 then found our base counts already match on the plates
(11) and on face 12 (8), and the one place they do not is 22/30: we answer 21,
MoI has 17 columns over a base of 8.

This measures the claim directly instead of fitting it: for every grid face and
axis, the arc length of the mid-row, ``ceil(L / 125)``, ``_axis_count``'s
reading, and the count after one/two control-net bisection levels starting from
``ceil(L / 125)``.  Face 22/30 is the only target; the rest is the control group
that says whether the rule is general or a coincidence on one face.

    python tests/_scratch/base_125.py [def] [angle] [step_mm]

Read-only; no product code is touched.
"""
import math
import os
import sys

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np
from pathlib import Path

from forgebridge import cad_cells as C, cad_source
from OCP.GCPnts import GCPnts_AbscissaPoint
from OCP.XCAFDoc import XCAFDoc_ShapeTool

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
STEP = float(sys.argv[3]) if len(sys.argv) > 3 else 125.0
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)

POLICY = (ANGLE, 0.0, 35.0)
BUDGET = 480000
MOI = {11: (14, 1), 12: (8, 1), 13: (6, 1), 14: (7, 1), 15: (7, 1),
       16: (14, 1), 17: (8, 1), 18: (6, 1), 19: (7, 1), 22: (17, 1),
       23: (15, 1), 26: (13, 2), 27: (15, 1), 28: (13, 2), 30: (17, 1),
       31: (7, 1)}


LEVELS = int(os.environ.get("LEVELS", "2"))


def grow(surf, bounds, axis, base_n):
    """Control-net bisection from ``base_n`` base cells, ``LEVELS`` deep."""
    curve, a, b = C._iso(surf, bounds, axis, 0.5)
    net = C._control_net(surf)
    if net is None:
        return None
    base = C._parameters(curve, base_n, a, b)
    geometry = surf.Surface().Surface()
    v_lo, v_hi = bounds[2], bounds[3]
    clipped = os.environ.get("FB_NET_CLIP", "1") != "0"

    def turn(lo, hi, _g=geometry, _l=v_lo, _h=v_hi, _n=net):
        if clipped:
            got = C._clipped_net_angle(_g, lo, hi, _l, _h)
            if got is not None:
                return got
        return C._column_net_angle(_n[0], _n[1], lo, hi, range(_n[0].shape[1]))

    cols = C._net_split(base, net[0], net[1], ANGLE, LEVELS, turn)
    return len(cols) - 1


print("%4s %3s %9s %6s %6s %6s %6s %6s   %s"
      % ("face", "ax", "length", "125", "axisN", "lv2", "MoI", "diff", "verdict"))
for i, (surf, bounds, rev, loops, sides) in enumerate(faces):
    if not sides:
        continue
    face = i + 1
    moi = MOI.get(face)
    for axis, pair in ((0, (2, 3)), (1, (0, 1))):
        curve, a, b = C._iso(surf, bounds, axis, 0.5)
        length = GCPnts_AbscissaPoint.Length_s(curve, a, b)
        k125 = max(1, int(math.ceil(length / STEP - 1e-9)))
        n = C._axis_count(surf, bounds, axis, POLICY, BUDGET, -1, 1)
        two = grow(surf, bounds, axis, k125)
        target = moi[0] if axis == 0 else moi[1]
        verdict = ""
        if k125 == target:
            verdict = "base=MoI" if two == target else "base ok, lv2 %+d" % (two - target)
        elif n == target:
            verdict = "axisN=MoI"
        print("%4d %3d %9.1f %6d %6d %6s %6d %6s   %s"
              % (face, axis, length, k125, n,
                 "-" if two is None else two, target,
                 "-" if two is None else "%+d" % (two - target), verdict))
