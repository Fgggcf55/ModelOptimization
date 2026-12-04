"""Separate the two rulers in MoI's face grid: base columns vs in-column refinement.

Section 138.  Sections 129/133/134 measured the plate faces' u bounds as "exact
equal-arc 1/n", which no NMTLib branch can produce (137: branch A is gated off,
branch B only offers parameter quarters, 138: SubdivideNodeFast is a 0.5 split).
Re-reading the same bounds shows why the readings disagreed: one grid is built by
*two* rules at once.

  * base lines      -> equal in ARC (k/n of the 3D length at v = 0.5)
  * in-column cuts  -> equal in PARAMETER (p_lo + (p_hi - p_lo) * j / 2^m)

so a fit over all bounds is dominated by whichever rule owns more of them, and
"n" comes out as 2x the truth (face 26 reads 16 instead of 8).

This probe classifies every bound against the two rulers and prints the worst
miss for each ruler separately, plus how many halvings each column took.

Usage: ./runtime/python.exe tests/_scratch/base_vs_refine.py [def] [face ...]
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
WANT = [int(x) for x in sys.argv[2:]] or [23, 26, 15]
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)

V, F = [], []
for line in open("D:/moi_capture/_oracle/hull4_moi.obj"):
    if line.startswith("v "):
        V.append([float(x) for x in line.split()[1:4]])
    elif line.startswith("f "):
        F.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
V = np.array(V)
V = np.stack([V[:, 0], -V[:, 2], V[:, 1]], axis=1)


def uv_of(surf, p):
    pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), surf)
    if not pr.NbPoints():
        return None
    a, b = pr.LowerDistanceParameters()
    return float(a), float(b)


def gap(surf, pts):
    w = 0.0
    for p in pts:
        pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), surf)
        if not pr.NbPoints():
            return 1e9
        w = max(w, pr.LowerDistance())
    return w


def arc_table(ad, vm, n=4001):
    xs = np.linspace(ad.FirstUParameter(), ad.LastUParameter(), n)
    acc = [0.0]
    prev = ad.Value(xs[0], vm)
    for x in xs[1:]:
        cur = ad.Value(x, vm)
        acc.append(acc[-1] + gp_Pnt(prev.X(), prev.Y(), prev.Z()).Distance(
            gp_Pnt(cur.X(), cur.Y(), cur.Z())))
        prev = cur
    return xs, np.array(acc)


for want in WANT:
    surf = faces[want - 1][0]
    ad = surf
    S = surf.Surface().Surface() if hasattr(surf, "Surface") else surf
    scale = (ad.LastUParameter() - ad.FirstUParameter())

    rows = []
    for f in F:
        if gap(S, [V[k] for k in f]) >= 0.5:
            continue
        us = [uv_of(S, V[k])[0] for k in f]
        rows.append((min(us), max(us)))
    rows.sort()
    bounds = sorted(set(round(r[0], 6) for r in rows) | set(round(r[1], 6) for r in rows))
    if not bounds:
        print("face %d: no polygons" % want)
        continue

    vm = 0.5 * (ad.FirstVParameter() + ad.LastVParameter())
    xs, acc = arc_table(ad, vm)
    total = acc[-1]
    a0 = float(np.interp(bounds[0], xs, acc))
    a1 = float(np.interp(bounds[-1], xs, acc))
    arc = [(float(np.interp(b, xs, acc)) - a0) / (a1 - a0) for b in bounds]
    par = [(b - bounds[0]) / (bounds[-1] - bounds[0]) for b in bounds]

    # base n: the largest n whose k/n lines cover >= 6 bounds to within 1e-4 arc
    best_n, best_hit, best_worst = None, 0, 0.0
    for n in range(4, 21):
        hit, worst = [], 0.0
        for a in arc:
            d = abs(a * n - round(a * n)) / n
            if d < 1e-4:
                hit.append(a)
                worst = max(worst, d)
        if len(hit) >= max(6, best_hit) and (len(hit) > best_hit):
            best_n, best_hit, best_worst = n, len(hit), worst * (a1 - a0)
    n = best_n or 1

    # classify: base lines are arc k/n; refinement points are param j/2^m inside a column
    base = [i for i, a in enumerate(arc) if abs(a * n - round(a * n)) / n < 1e-4]
    refine = [i for i in range(len(bounds)) if i not in base]
    worst_param = 0.0
    halvings = []
    for i in refine:
        lo = max([bounds[j] for j in base if bounds[j] <= bounds[i]] or [bounds[0]])
        hi = min([bounds[j] for j in base if bounds[j] >= bounds[i]] or [bounds[-1]])
        if hi <= lo:
            continue
        t = (bounds[i] - lo) / (hi - lo)
        m = min(range(1, 7), key=lambda k: min(abs(t - j / 2 ** k) for j in range(1, 2 ** k)))
        d = min(abs(t - j / 2 ** m) for j in range(1, 2 ** m))
        halvings.append((bounds[i], m, d))
        worst_param = max(worst_param, d * (hi - lo) / scale * (a1 - a0))

    print("\nface %d: %d polys, %d distinct u bounds, u arc %.1f mm" %
          (want, len(rows), len(bounds), total))
    print("  base n = %d covers %d/%d bounds; worst |arc - k/%d| = %.3f mm"
          % (n, len(base), len(bounds), n, best_worst))
    print("  %d refinement bounds, worst |param - (lo + (hi-lo)*j/2^m)| = %.3f mm"
          % (len(refine), worst_param))
    print("  column halvings: " + ", ".join("%.4f->2^-%d" % (b, m) for b, m, d in halvings))
    print("  bound      param    arc     k/n miss mm   class")
    for i, (b, a) in enumerate(zip(bounds, arc)):
        miss = abs(a * n - round(a * n)) / n * (a1 - a0)
        print("   %9.6f %8.6f %8.6f   %8.3f    %s" %
              (b, par[i], a, miss, "base" if i in base else "refine"))
    # cells per base column, and the count a uniform n-column grid would need to match
    print("  cells: %d  (base %d + %d extra)" % (len(bounds) - 1, n, len(bounds) - 1 - n))
