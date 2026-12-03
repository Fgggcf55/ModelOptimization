"""Are the 15 cells' u-boundaries the surface's own knot lines?

Section 134. The tree can only produce dyadic parameter positions
(SubdivideNode = midpoint + SnapToKnots(ext/10000)), and FindTessellationSplits
branch A (the only count formula, n = int(L/maxEdge+1)) is gated on sag==0 &&
angle==0. Neither can give 11 equal-arc columns, so the split positions must be
injected from somewhere else. The cheapest remaining candidate is the surface's
own knot vector: a uniform-knot spline's knot lines are equal in parameter and,
if the importer reparametrises by arc length, equal in arc too.

Prints, per face: degree, pole count, unique knots, and for each of the three
candidate rules (k/n equal parameter, k/n equal arc, knot lines) the worst miss
against the 15 measured cell boundaries.

Usage: ./runtime/python.exe tests/_scratch/knots_vs_cells.py 9 23
"""
import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.gp import gp_Pnt

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
WANT = int(sys.argv[2]) if len(sys.argv) > 2 else 23
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
surf = faces[WANT - 1][0]
S = surf.Surface().Surface() if hasattr(surf, "Surface") else surf

# --- surface structure -------------------------------------------------------
print("surface:", S.DynamicType().Name())
if hasattr(S, "UDegree"):
    print("degree u/v = %d/%d  poles u/v = %d/%d"
          % (S.UDegree(), S.VDegree(), S.NbUPoles(), S.NbVPoles()))
    uk = list(S.UKnots()); vk = list(S.VKnots())
    um = list(S.UMultiplicities()); vm = list(S.VMultiplicities())
    u0, u1 = S.UKnot(1), S.UKnot(S.NbUKnots())
    v0, v1 = S.VKnot(1), S.VKnot(S.NbVKnots())
    print("u domain [%.9f, %.9f]  v domain [%.9f, %.9f]" % (u0, u1, v0, v1))
    print("u unique knots (%d):" % len(uk))
    for k, m in zip(uk, um):
        print("   %12.9f  mult %d   frac %.6f" % (k, m, (k - u0) / (u1 - u0)))
    interior = [k for k in uk if u0 + 1e-12 < k < u1 - 1e-12]
    print("u interior knots: %d  => %d spans" % (len(interior), len(interior) + 1))

# --- measured cell boundaries ------------------------------------------------
V, F = [], []
for line in open("D:/moi_capture/_oracle/hull4_moi.obj"):
    if line.startswith("v "):
        V.append([float(x) for x in line.split()[1:4]])
    elif line.startswith("f "):
        F.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
V = np.array(V)
V = np.stack([V[:, 0], -V[:, 2], V[:, 1]], axis=1)


def uv(p):
    pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), S)
    if not pr.NbPoints():
        return None
    a, b = pr.LowerDistanceParameters()
    return float(a), float(b)


def gap(pts):
    w = 0.0
    for p in pts:
        pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), S)
        if not pr.NbPoints():
            return 1e9
        w = max(w, pr.LowerDistance())
    return w


mine = [(i, f) for i, f in enumerate(F) if gap(V[f]) < 0.5]
rows = []
for i, f in mine:
    pts = [uv(V[k]) for k in f]
    us = [p[0] for p in pts]
    rows.append((min(us), max(us)))
rows.sort()
bounds = sorted(set(round(r[0], 6) for r in rows) | set(round(r[1], 6) for r in rows))
print("\nface %d: %d polygons, %d distinct u bounds" % (WANT, len(rows), len(bounds)))

# --- arc length ruler along v = 0.5 -----------------------------------------
GeomLProp = None
try:
    ad = surf  # already a BRepAdaptor_Surface from cad_cells._faces
    vm = 0.5 * (ad.FirstVParameter() + ad.LastVParameter())
    xs = np.linspace(ad.FirstUParameter(), ad.LastUParameter(), 4001)
    acc = [0.0]
    prev = ad.Value(xs[0], vm)
    from OCP.gp import gp_Pnt as P
    for x in xs[1:]:
        cur = ad.Value(x, vm)
        acc.append(acc[-1] + P(prev.X(), prev.Y(), prev.Z()).Distance(P(cur.X(), cur.Y(), cur.Z())))
        prev = cur
    acc = np.array(acc)
    total = acc[-1]

    def arclen(u):
        return float(np.interp(u, xs, acc))

    print("u arc length at v=0.5: %.3f mm" % total)

    a0, a1 = arclen(bounds[0]), arclen(bounds[-1])
    print("  bound      param frac   arc frac")
    for b in bounds:
        print("  %9.6f  %9.6f  %9.6f" % (b, (b - bounds[0]) / (bounds[-1] - bounds[0]),
                                         (arclen(b) - a0) / (a1 - a0)))

    def resid(vals, n):
        """worst |x - nearest k/n| over vals"""
        return max(abs(x - round(x * n) / n) for x in vals)

    pv = [(b - bounds[0]) / (bounds[-1] - bounds[0]) for b in bounds]
    av = [(arclen(b) - a0) / (a1 - a0) for b in bounds]
    print("\n  0..1 residual to k/n (frac of total):")
    for n in (4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17):
        print("   n=%2d  param %.2e  arc %.2e" % (n, resid(pv, n), resid(av, n)))

    # Base-only reading: the n that explains the most bounds is the base count,
    # and the bounds it explains are the base grid (the rest are refinements).
    best, best_hit = None, -1
    for n in range(4, 20):
        hit = [b for b, a in zip(bounds, av) if abs(a - round(a * n) / n) < 1e-3]
        if len(hit) > best_hit:
            best, best_hit = n, len(hit)
    hit_arc = [b for b, a in zip(bounds, av) if abs(a - round(a * best) / best) < 1e-3]
    print("\n  base n = %d explains %d/%d bounds" % (best, len(hit_arc), len(bounds)))
    print("   worst |arc - k/%d|      %.2e frac = %.3f mm"
          % (best, max(abs(a - round(a * best) / best)
                       for b, a in zip(bounds, av) if b in hit_arc),
             max(abs(a - round(a * best) / best)
                 for b, a in zip(bounds, av) if b in hit_arc) * (a1 - a0)))
    print("   worst |param - k/%d|    %.2e frac = %.3f mm"
          % (best, max(abs(p - round(p * best) / best)
                       for b, p in zip(bounds, pv) if b in hit_arc),
             max(abs(p - round(p * best) / best)
                 for b, p in zip(bounds, pv) if b in hit_arc) * (a1 - a0)))
except Exception as exc:
    print("arc ruler failed:", exc)

# --- knot comparison --------------------------------------------------------
if hasattr(S, "UKnots"):
    us = sorted(set(uk))
    worst = 0.0
    for b in bounds:
        worst = max(worst, min(abs(b - k) for k in us))
    print("\nworst miss of any bound to a u-knot: %.9f (param)" % worst)
    hit = [b for b in bounds if min(abs(b - k) for k in us) < 1e-6]
    print("bounds that ARE knots: %d / %d" % (len(hit), len(bounds)))
