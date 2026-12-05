"""Run MoI's own paving rule on a face and count the leaves.

    python tests/_scratch/pave_probe.py [def] [angle] [face ...]

The rule, read from NMTLib 0x180541890 (TestAgainstTolerances) and 0x1805c9830
(my_compute_net_constants):

  angle_u = max over the control net's v-isolines of the total turn (degrees)
            accumulated along the u direction of that polyline
  angle_v = the same with the axes swapped
  if angle_u > FaceAngleTol or angle_v > FaceAngleTol -> split, on the larger one
  else -> leaf

and SubdivideNode (0x18049c508) cuts at (lo+hi)/2, then snaps to a knot within
span/10000.  tree_root.py showed the root really is the whole natural domain, so
this recursion has no free parameter beyond the angle tolerance.

Prints the leaf count against MoI's own polygon count.  Face 23/26 are the clean
test: v has two poles, so angle_v is identically zero and the answer is a
one-dimensional count.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.gp import gp_Pnt

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
WANT = [int(x) for x in sys.argv[3:]] or [23, 26]
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)


def turn_sum(pts):
    """Total turn in degrees along a polyline, skipping degenerate steps."""
    p = np.array(pts, dtype=float)
    if len(p) < 3:
        return 0.0
    seg = np.diff(p, axis=0)
    ln = np.linalg.norm(seg, axis=1)
    mx = np.abs(p).max() + 1.0
    keep = ln > mx * 1e-5
    seg, ln = seg[keep], ln[keep]
    if len(seg) < 2:
        return 0.0
    u = seg / ln[:, None]
    c = np.clip((u[:-1] * u[1:]).sum(1), -1.0, 1.0)
    return float(np.degrees(np.arccos(c)).sum())


def _poles(b):
    nu, nv = b.NbUPoles(), b.NbVPoles()
    return np.array([[[b.Pole(i + 1, j + 1).X(), b.Pole(i + 1, j + 1).Y(),
                       b.Pole(i + 1, j + 1).Z()] for j in range(nv)] for i in range(nu)])


def _seg_angles(b, bb):
    """Per-Bezier-span turns: gw_surface is a *list of spans*, not one net.

    my_compute_net_constants walks `*puVar4` spans (each `puVar4[1]` weighted
    poles) and takes the maximum turn of any single span.  So the reading is
    per Bezier piece, not the whole clipped net.
    """
    uk = [b.UKnot(i) for i in range(1, b.NbUKnots() + 1)]
    vk = [b.VKnot(i) for i in range(1, b.NbVKnots() + 1)]
    au = av = 0.0
    for k in range(len(uk) - 1):
        if uk[k + 1] - uk[k] <= 1e-12:
            continue
        c = b.Copy()
        c.Segment(uk[k], uk[k + 1], bb[2], bb[3])
        p = _poles(c)
        au = max(au, max(turn_sum(p[:, j, :]) for j in range(p.shape[1])))
    for k in range(len(vk) - 1):
        if vk[k + 1] - vk[k] <= 1e-12:
            continue
        c = b.Copy()
        c.Segment(bb[0], bb[1], vk[k], vk[k + 1])
        p = _poles(c)
        av = max(av, max(turn_sum(p[i, :, :]) for i in range(p.shape[0])))
    return au, av


def net_angles(b):
    return _seg_angles(b, b.Bounds())


def snap(mid, knots, span):
    """SnapToKnots: nearest knot inside span/10000, else the midpoint."""
    d = np.abs(np.array(knots) - mid)
    j = int(np.argmin(d))
    return knots[j] if d[j] <= span / 1e4 else mid


def leaves(b, depth=0, cap=4000):
    """Recurse; return (list of leaves, max depth)."""
    au, av = net_angles(b)
    if au <= ANGLE and av <= ANGLE:
        return [(b, depth)], depth
    if depth > 24:
        return [(b, depth)], depth
    bb = b.Bounds()
    out, dep = [], depth
    if au >= av:
        knots = [b.UKnot(i) for i in range(1, b.NbUKnots() + 1)]
        mid = snap(0.5 * (bb[0] + bb[1]), knots, bb[1] - bb[0])
        for lo, hi in ((bb[0], mid), (mid, bb[1])):
            c = b.Copy()
            c.Segment(lo, hi, bb[2], bb[3])
            o, d = leaves(c, depth + 1, cap)
            out += o
            dep = max(dep, d)
            if len(out) > cap:
                return out, dep
    else:
        knots = [b.VKnot(i) for i in range(1, b.NbVKnots() + 1)]
        mid = snap(0.5 * (bb[2] + bb[3]), knots, bb[3] - bb[2])
        for lo, hi in ((bb[2], mid), (mid, bb[3])):
            c = b.Copy()
            c.Segment(bb[0], bb[1], lo, hi)
            o, d = leaves(c, depth + 1, cap)
            out += o
            dep = max(dep, d)
            if len(out) > cap:
                return out, dep
    return out, dep


MOI = {23: 15, 24: 77, 26: 13, 22: 17, 21: 18, 1: 9, 20: 1, 12: 2}
for n in WANT:
    b = faces[n - 1][0].Surface().Surface()
    au, av = net_angles(b)
    ls, dep = leaves(b)
    us = sorted(set(round(c.Bounds()[0], 6) for c, _ in ls))
    print("face %2d  root angles u %7.2f  v %7.2f  ->  %4d leaves, depth %d   MoI %d  %s"
          % (n, au, av, len(ls), dep, MOI.get(n, -1),
             "MATCH" if len(ls) == MOI.get(n, -1) else
             ("%.2fx" % (len(ls) / MOI[n]) if n in MOI else "")))
    if len(ls) <= 40:
        print("     u splits " + " ".join("%.4f" % x for x in us))
