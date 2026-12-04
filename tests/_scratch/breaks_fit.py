"""Does the control-net bisection reproduce MoI's column count from a base grid?

Section 155.6 asks for one thing: replace "whole-edge doubling" with
"per-base-cell bisection".  The measurement that decides whether that can work
is cheap: for every grid face and every axis, take ``_axis_count``'s own reading
(that is the base grid the section calls "base cells"), then run
``_net_split`` on it for two and three levels and compare the resulting count
with MoI's own columns on that face.

    python tests/_scratch/breaks_fit.py [def] [angle]

No product code is touched; this only reads.
"""
import os
import sys

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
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

POLICY = (ANGLE, 0.0, 35.0)
BUDGET = 480000
# MoI's own cell counts, read in section 155.1 (columns x rows).
MOI = {11: (14, 1), 12: (8, 1), 13: (6, 1), 14: (7, 1), 15: (7, 1),
       16: (14, 1), 17: (8, 1), 18: (6, 1), 19: (7, 1), 22: (17, 1),
       23: (15, 1), 26: (13, 2), 27: (15, 1), 28: (13, 2), 30: (17, 1),
       31: (7, 1)}


def split_count(surf, bounds, axis, levels, start_at_one=False):
    """Cells after ``levels`` bisections of the control net, from the base grid."""
    curve, a, b = C._iso(surf, bounds, axis, 0.5)
    net = C._control_net(surf)
    if net is None:
        return None
    # ``_axis_count`` needs the other direction's width; one cell is the honest
    # first reading and it is what the settle starts from.
    n = C._axis_count(surf, bounds, axis, POLICY, BUDGET, -1, 1)
    base = np.array([a, b], float) if start_at_one else C._parameters(curve, n, a, b)
    geometry = surf.Surface().Surface()
    v_lo, v_hi = bounds[2], bounds[3]
    clipped = os.environ.get("FB_NET_CLIP", "1") != "0"

    def turn(lo, hi, _g=geometry, _l=v_lo, _h=v_hi, _n=net):
        if clipped:
            got = C._clipped_net_angle(_g, lo, hi, _l, _h)
            if got is not None:
                return got
        return C._column_net_angle(_n[0], _n[1], lo, hi, range(_n[0].shape[1]))

    cols = C._net_split(base, net[0], net[1], ANGLE, levels, turn)
    return n, len(cols) - 1, base, cols


print("%4s %3s %6s %6s %6s %6s %6s   %s"
      % ("face", "ax", "axisN", "lv2", "lv3", "one", "MoI", "verdict"))
for i, (surf, bounds, rev, loops, sides) in enumerate(faces):
    if not sides:
        continue
    face = i + 1
    moi = MOI.get(face)
    for axis, pair in ((0, (2, 3)), (1, (0, 1))):
        got = split_count(surf, bounds, axis, 2)
        if got is None:
            print("%4d %3d %6s %6s %6s %6s %6s   no control net"
                  % (face, axis, "-", "-", "-", "-", "-"))
            continue
        n, two, base, cols2 = got
        three = split_count(surf, bounds, axis, 3)[1]
        one = split_count(surf, bounds, axis, 12, start_at_one=True)[1]
        target = moi[0] if axis == 0 else moi[1]
        print("%4d %3d %6d %6d %6d %6s %6d   %+d"
              % (face, axis, n, two, three, one, target, two - target))
