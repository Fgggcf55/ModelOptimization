"""Is the per-cell angle read on the *parent* net, or on the net of the sub-surface?

    python tests/_scratch/net_clip.py [def] [face] [n0] [depth]

`06` §143.5 left one question open: with a 9-column base our control net puts only the
last cell over 12 deg, so the recursion stops at 11 columns, while MoI cuts the
eighth cell twice and the ninth three times (14 columns).

`my_compute_net_constants` (`0x1805c9830`) does not scan the parent net and keep the
poles whose Greville abscissa falls inside the cell.  It walks a `gw_surface`
(`param_3`) pole by pole, skipping the ones marked `+DBL_MAX`, and the only place
`param_2` (the node's `IwExtent2d`, four doubles at +0x00/+0x08/+0x10/+0x18) is used
is to map normalised 0..1 samples into the extent -- i.e. the `gw_surface` handed in
is already the net of the **sub-surface restricted to the extent**, built by knot
insertion, with the poles outside the extent sentinel-marked (`0x1805c9830:568-620`).

This probe measures both readings on the same cells: our Greville-window (`app`) and
the control net of `SplitBSplineSurface([a,b] x full v)` (`clip`), and runs the
bisection with each.
"""
import os, sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.GeomConvert import GeomConvert


def greville(knots, degree, n_poles):
    return np.asarray([float(sum(knots[i + 1:i + degree + 1])) / max(degree, 1)
                       for i in range(n_poles)])


def net(geometry):
    pu, pv = geometry.NbUPoles(), geometry.NbVPoles()
    pts = np.array([[(np.array(geometry.Pole(i + 1, j + 1).Coord())
                      / geometry.Weight(i + 1, j + 1))
                     for j in range(pv)] for i in range(pu)])
    knots = []
    for k, m in zip(list(geometry.UKnots()), list(geometry.UMultiplicities())):
        knots.extend([float(k)] * int(m))
    return pts, greville(knots, geometry.UDegree(), pu)


def net_turn(pts):
    worst = 0.0
    for r in range(pts.shape[1]):
        p = pts[:, r, :]
        total = 0.0
        for i in range(len(p) - 2):
            a, b = p[i + 1] - p[i], p[i + 2] - p[i + 1]
            na, nb = np.linalg.norm(a), np.linalg.norm(b)
            if na < 1e-9 or nb < 1e-9:
                continue
            total += np.arccos(float(np.clip(a @ b / (na * nb), -1.0, 1.0)))
        worst = max(worst, np.degrees(total))
    return worst


def clip_turn(geometry, a, b, v0, v1):
    """Control-net turn of the sub-surface u in [a, b], v in [v0, v1]."""
    try:
        sub = GeomConvert.SplitBSplineSurface_s(geometry, float(a), float(b),
                                                float(v0), float(v1), True)
    except Exception as exc:                                    # pragma: no cover
        return float("nan"), 0
    if sub is None:
        return float("nan"), 0
    pts, _ = net(sub)
    return net_turn(pts), pts.shape[0]


def window_turn(poles, gu, a, b):
    idx = [j for j, x in enumerate(gu) if a - 1e-9 <= x <= b + 1e-9]
    if len(idx) < 3:
        lo = max(0, min(range(len(gu)), key=lambda j: abs(gu[j] - a)) - 1)
        hi = min(len(gu) - 1,
                 min(range(len(gu)), key=lambda j: abs(gu[j] - b)) + 1)
        idx = list(range(lo, hi + 1))
    idx = sorted({min(j, len(gu) - 1) for j in idx})
    if len(idx) < 3:
        return 0.0
    return net_turn(poles[idx])


def split(cols, read, budget, depth):
    cols = list(cols)
    for _ in range(depth):
        out = [cols[0]]
        changed = False
        for a, b in zip(cols[:-1], cols[1:]):
            if read(a, b) > budget:
                out.extend([0.5 * (a + b), b])
                changed = True
            else:
                out.append(b)
        cols = out
        if not changed:
            break
    return cols


IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
FACE = int(sys.argv[2]) if len(sys.argv) > 2 else 11
N0 = int(sys.argv[3]) if len(sys.argv) > 3 else 9
DEPTH = int(sys.argv[4]) if len(sys.argv) > 4 else 2
BUDGET = 12.0

doc, label = cad_source.read_definition(
    Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad") / ("%d.xbf" % IDENT))
faces, _ = C._faces(XCAFDoc_ShapeTool.GetShape_s(label), tolerant=True)
surf, bounds, rev, loops, sides = faces[FACE - 1]
g = surf.Surface()
if hasattr(g, "Surface"):
    g = g.Surface()
poles, gu = net(g)
print("face %d  poles %dx%d  bounds u %.4f..%.4f v %.4f..%.4f"
      % (FACE, poles.shape[0], poles.shape[1],
         bounds[0], bounds[1], bounds[2], bounds[3]))

curve, a0, b0 = C._iso(surf, bounds, 0, 0.5)
base = list(C._parameters(curve, N0, a0, b0))
print("base %d cells (equal arc): %s" % (N0, " ".join("%.5f" % x for x in base)))

v0, v1 = bounds[2], bounds[3]
print("\ncell            poles  window deg   clip deg  clip poles")
for a, b in zip(base[:-1], base[1:]):
    w = window_turn(poles, gu, a, b)
    c, npole = clip_turn(g, a, b, v0, v1)
    flag = "  <-- over" if (w > BUDGET) != (c > BUDGET) else ""
    print("[%.5f,%.5f]  %3d   %8.2f   %8.2f    %3d%s"
          % (a, b, sum(1 for x in gu if a <= x <= b), w, c, npole, flag))

for name, read in (("window", lambda a, b: window_turn(poles, gu, a, b)),
                   ("clip", lambda a, b: clip_turn(g, a, b, v0, v1)[0])):
    got = split(base, read, BUDGET, DEPTH)
    print("\n%s  base %d + depth %d -> %d cells" % (name, N0, DEPTH, len(got) - 1))
    print("  " + " ".join("%.5f" % x for x in got))
