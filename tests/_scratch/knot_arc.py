"""Are MoI's cut points on its own knots, and is the spacing equal in arc?

    python tests/_scratch/knot_arc.py [def] [face ...]

arc_lines.py showed that MoI's interior u lines land on dyadic multiples of an
arc-length unit (face 22: 0.0313 0.0157 x8 0.0312 0.0625 0.125 x6, worst miss
1.4e-4; face 26: 0.125 x5 plus a three-way 0.0271/0.0300/0.0679 at the front; face
23: 0.0222 x4 then 0.0455 x2 then 0.0909 x9, one line off by 4%).

SubdivideByBlock (0x18049b67c) does not bisect: it calls
IwSurface::FindTessellationSplits(surface, 0, extent, tol, angle_deg, tol2,
span_v, &splits) and cuts at whatever that returns.  So the "midpoint k-d" of
162 is only SubdivideNodeFast's path.

That leaves the dyadic pattern unexplained either way: a ruler that works from
curvature should not produce exact 1/11 and 1/8 multiples.  Unless it works on
knots -- MoI reparametrises on import (162.3), and its knots there are dyadic
(163.2).  This probe puts both tables in arc length and asks whether each cut
point sits on a knot.

Also reported: the modal spacing in arc length (the "base cell"), how many
periods fit, and how far each cut point is from the nearest knot.
"""
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.gp import gp_Pnt

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
WANT = [int(x) for x in sys.argv[2:]] or [23, 26, 22]
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
owner = np.array(json.loads(Path("tests/_scratch/_out/moi_owner.json").read_text())["owner"])

V, F = [], []
for line in open("D:/moi_capture/_oracle/hull4_moi.obj", encoding="utf-8", errors="ignore"):
    if line.startswith("v "):
        V.append([float(x) for x in line.split()[1:4]])
    elif line.startswith("f "):
        F.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
V = np.array(V)
V = np.stack([V[:, 0], -V[:, 2], V[:, 1]], axis=1)

N_SAMP = 12000


def uv_of(surf, p):
    pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*[float(x) for x in p]), surf.Surface().Surface())
    return pr.LowerDistanceParameters() if pr.NbPoints() else None


def dedupe(x, tol=1e-4):
    x = np.sort(np.asarray(x, float))
    x = x[np.isfinite(x)]
    if not len(x):
        return x
    keep = [x[0]]
    for q in x[1:]:
        if q - keep[-1] > tol:
            keep.append(q)
    return np.array(keep)


def knots(g, iu=True):
    n = g.NbUKnots() if iu else g.NbVKnots()
    return np.array([g.UKnot(i) if iu else g.VKnot(i) for i in range(1, n + 1)])


for n in WANT:
    surf, bounds, rev, loops, sides = faces[n - 1]
    g = surf.Surface().Surface()
    bb = g.Bounds()
    u0, u1, v0, v1 = bb[0], bb[1], bb[2], bb[3]
    vmid = 0.5 * (v0 + v1)
    us = np.linspace(u0, u1, N_SAMP + 1)
    P = np.array([[surf.Value(float(u), float(vmid)).X(), surf.Value(float(u), float(vmid)).Y(),
                   surf.Value(float(u), float(vmid)).Z()] for u in us])
    L = np.linalg.norm(np.diff(P, axis=0), axis=1)
    cum = np.concatenate([[0.0], np.cumsum(L)])
    total = cum[-1]

    # interior grid lines, by parameter direction (arc_lines.py's classifier)
    uline = []
    for i in np.where(owner == n - 1)[0]:
        p = np.array([uv_of(surf, V[j]) for j in F[i]])
        if not np.all(np.isfinite(p)):
            continue
        for k in range(len(p)):
            a, b = p[k], p[(k + 1) % len(p)]
            if abs(a[1] - b[1]) > 10 * abs(a[0] - b[0]) and abs(a[1] - b[1]) > 0.3:
                uline.append(0.5 * (a[0] + b[0]))
    uu = dedupe(uline)
    ss = np.interp(uu, us, cum) / total if len(uu) else np.zeros(0)

    kn = knots(g, True)
    ks = np.interp(kn, us, cum) / total

    print("=" * 78)
    print("face %d   arc %.1f mm   %d u lines   %d u knots" % (n, total, len(uu), len(kn)))
    print("  cut s : " + " ".join("%.4f" % x for x in ss))
    print("  cut mm: " + " ".join("%.0f" % (x * total) for x in ss))
    ds = np.diff(ss)
    print("  ds    : " + " ".join("%.4f" % x for x in ds))
    if len(ds):
        cnt = Counter(np.round(ds, 4))
        print("  modal ds %.4f x%d  = %.1f mm" % (cnt.most_common(1)[0][0],
                                                  cnt.most_common(1)[0][1],
                                                  cnt.most_common(1)[0][0] * total))
        guess = int(round(1.0 / cnt.most_common(1)[0][0]))
        res = ss * guess
        print("  1/%.4f -> N guess %d ;  s*N mod 1 : %s"
              % (cnt.most_common(1)[0][0], guess,
                 " ".join("%.3f" % (x - round(x)) for x in res)))
    # do the cut points sit on knots, in arc length?
    if len(ks):
        dk = np.array([np.min(np.abs(ks - x)) for x in ss])
        print("  cut -> nearest knot in s : " + " ".join("%.4f" % x for x in dk))
        print("  worst %.4f (= %.1f mm)   under 1e-3: %d/%d"
              % (dk.max(), dk.max() * total, int((dk < 1e-3).sum()), len(dk)))
    print("  knot s: " + " ".join("%.4f" % x for x in ks[:24]))
