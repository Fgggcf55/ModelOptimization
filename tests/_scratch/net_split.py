"""Does "bisect a column while its control-net turn exceeds the angle budget" rebuild MoI's columns?

    python tests/_scratch/net_split.py [def] [face] [angle] [n0]

`06` §131 read the criterion out of `my_compute_net_constants` + `TestAgainstTolerances`:
the number compared against `cache+0x438` (12 deg on a curved face) is not the
geometric turn of the row but the turn of the **control net**, which on a ruled
band can be two orders of magnitude larger than the surface appears to turn.  A
column that fails is split at its parameter midpoint and both halves are asked
again -- `SubdivideNode`'s only split, `SubdivideByBlock`'s only staircase.

The script starts from our own equal-arc columns (`n0` cells), runs that
recursion, and prints the resulting set next to MoI's own, so the rule can be
judged by columns rather than by prose.
"""
import os, sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool


def greville(knots, degree, n_poles):
    return np.asarray([float(sum(knots[i + 1:i + degree + 1])) / degree
                       for i in range(n_poles)])


def net_angle(pts):
    total = 0.0
    for i in range(len(pts) - 2):
        a, b = pts[i + 1] - pts[i], pts[i + 2] - pts[i + 1]
        na, nb = np.linalg.norm(a), np.linalg.norm(b)
        if na < 1e-9 or nb < 1e-9:
            continue
        total += np.arccos(float(np.clip(a @ b / (na * nb), -1.0, 1.0)))
    return np.degrees(total)


def load(face):
    doc, label = cad_source.read_definition(
        Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad") / "9.xbf")
    sh = XCAFDoc_ShapeTool.GetShape_s(label)
    faces, _ = C._faces(sh, tolerant=True)
    surf = faces[face - 1][0]
    g = surf.Surface()
    if hasattr(g, "Surface"):
        g = g.Surface()
    pu, pv = g.NbUPoles(), g.NbVPoles()
    pts = np.array([[(np.array(g.Pole(i + 1, j + 1).Coord()) / g.Weight(i + 1, j + 1))
                     for j in range(pv)] for i in range(pu)])
    uk = []
    for k, m in zip(list(g.UKnots()), list(g.UMultiplicities())):
        uk.extend([float(k)] * int(m))
    return pts, greville(uk, g.UDegree(), pu)


def column_angle(pts, gu, a, b):
    """Worst control-net turn over the rows inside [a, b]."""
    idx = [j for j, x in enumerate(gu) if a - 1e-9 <= x <= b + 1e-9]
    if len(idx) < 3:
        lo = max(0, min(range(len(gu)), key=lambda j: abs(gu[j] - a)) - 1)
        hi = min(len(gu) - 1, min(range(len(gu)), key=lambda j: abs(gu[j] - b)) + 1)
        idx = list(range(lo, hi + 1))
    idx = [min(j, len(gu) - 1) for j in idx]
    return max(net_angle(pts[idx, r, :]) for r in range(pts.shape[1]))


def split(pts, gu, cols, budget, lines=1):
    cols = list(cols)
    for _ in range(lines):
        out = [cols[0]]
        for a, b in zip(cols[:-1], cols[1:]):
            if column_angle(pts, gu, a, b) > budget:
                out.extend([0.5 * (a + b), b])
            else:
                out.append(b)
        if len(out) == len(cols):
            break
        cols = out
    return cols


IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
FACE = int(sys.argv[2]) if len(sys.argv) > 2 else 11
ANGLE = float(sys.argv[3]) if len(sys.argv) > 3 else 12.0
N0 = int(sys.argv[4]) if len(sys.argv) > 4 else 8
LINES = int(sys.argv[5]) if len(sys.argv) > 5 else 6

MOI = {
    11: [0.0, 0.12462, 0.24963, 0.36811, 0.47610, 0.57996, 0.68433, 0.78951,
         0.84282, 0.86947, 0.89613, 0.92209, 0.94806, 0.97403, 1.0],
    16: [0.0, 0.12462, 0.24963, 0.36811, 0.47610, 0.57996, 0.68433, 0.78951,
         0.84282, 0.86947, 0.89613, 0.92209, 0.94806, 0.97403, 1.0],
}

pts, gu = load(FACE)
start = list(np.linspace(0.0, 1.0, N0 + 1))
got = split(pts, gu, start, ANGLE, LINES)
print("face %d  poles %dx%d  budget %.1f deg" % (FACE, pts.shape[0], pts.shape[1], ANGLE))
print("  equal-arc %d cells -> %d cells after bisection" % (N0, len(got) - 1))
print("  ours: " + " ".join("%.4f" % x for x in got))
if FACE in MOI:
    moi = MOI[FACE]
    print("  moi : " + " ".join("%.4f" % x for x in moi))
    if len(got) == len(moi):
        d = np.abs(np.asarray(got) - np.asarray(moi)) * 1146.0
        print("  same count; column offsets (mm along a 1,146 mm row): %s"
              % " ".join("%.0f" % x for x in d))
    else:
        print("  count differs: %d vs %d" % (len(got) - 1, len(moi) - 1))

# --- second experiment: start from our own equal-arc columns, cap the depth ----
if os.environ.get("FB_NET_START") == "arc":
    _doc, _label = cad_source.read_definition(
        Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad") / ("%d.xbf" % IDENT))
    faces, edges = C._faces(XCAFDoc_ShapeTool.GetShape_s(_label), tolerant=True)
    surf, bounds, rev, loops, sides = faces[FACE - 1]
    curve, a, b = C._iso(surf, bounds, 0, 0.5)
    start = list(C._parameters(curve, N0, a, b))
    for lines in (1, 2, 3, 4, 6):
        got = split(pts, gu, start, ANGLE, lines)
        print("  depth %d: %2d cells from our %d equal-arc columns" % (lines, len(got) - 1, N0))
