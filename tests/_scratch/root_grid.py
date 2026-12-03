"""Is the in-face grid rooted at the boundary nodes, or at a fixed base grid?

    python tests/_scratch/root_grid.py [def] [face ...]

Section 126 found face 23/27's 15 u cells on a 43.87-unit integer grid: widths
1,1,1,1 | 2,2 | 4x9, i.e. the coarse tier (4 units, 0.0912 of the span) is not a
power-of-two fraction of the whole face, so the bisection tree cannot be rooted
at the whole face.  Two candidates were left open:

  (1) the root is a base grid of 11 columns, most likely the boundary node set;
  (2) the root is a fixed 11-way split of the parameter domain.

This probe separates them with a pure measurement: take every MoI vertex that
sits on the face's v-extremes (the two long edges running along u), read its u,
and ask whether the coarse cell boundaries are a *subset* of those u values.

  * subset  -> the base grid is the boundary node set (candidate 1);
  * disjoint -> the grid lines are independent of the boundary sampling
               (candidate 2, go read BuildTreeWithSubdivision 0x18051db50).
"""
import sys
sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.gp import gp_Pnt

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
WANT = [int(x) for x in sys.argv[2:]] or [23, 26]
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
surfs = [f[0] for f in faces]


def uv(surf, p):
    pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), surf.Surface().Surface())
    if not pr.NbPoints():
        return None
    v = pr.LowerDistanceParameters()
    return float(v[0]), float(v[1])


def cluster(vals, tol):
    out = []
    for x in sorted(vals):
        if out and x - out[-1][0] <= tol:
            c, n = out[-1]
            out[-1] = ((c * n + x) / (n + 1.0), n + 1)
        else:
            out.append((x, 1))
    return out


for k in WANT:
    surf = surfs[k - 1]
    mine = []
    for i, f in enumerate(F):
        ok = True
        for p in V[f]:
            pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), surf.Surface().Surface())
            if not pr.NbPoints() or pr.LowerDistance() > 0.5:
                ok = False
                break
        if ok:
            mine.append(i)
    if not mine:
        print("face %d: no polygon binds" % k)
        continue

    share = {}
    for i in mine:
        for vi in F[i]:
            share[vi] = share.get(vi, 0) + 1

    rows = []
    for vi in sorted(share):
        r = uv(surf, V[vi])
        if r:
            rows.append((r[0], r[1], share[vi], vi))
    uv_arr = np.array([[a, b] for a, b, _, _ in rows])
    u_all, v_all = uv_arr[:, 0], uv_arr[:, 1]

    # the two long edges: v at its extremes (2% of the v span)
    vlo, vhi = v_all.min(), v_all.max()
    band = 0.02 * (vhi - vlo)
    edge = np.array([(u, s, vi) for u, v, s, vi in rows
                     if v <= vlo + band or v >= vhi - band])
    # cell boundaries: shared by 2+ polygons and not on the v extremes
    inner = np.array(sorted({u for u, v, s, vi in rows
                             if s >= 2 and vlo + band < v < vhi - band}))
    inner = np.array([c for c, _ in cluster(list(inner), 1e-4)])

    print("\nface %2d  polys %d  verts %d   v span %.4f..%.4f" % (k, len(mine), len(rows), vlo, vhi))
    print("  boundary nodes on the v extremes: %d" % len(edge))
    eu = np.array([c for c, _ in cluster(list(edge[:, 0]), 1e-4)])
    print("  their u: %s" % " ".join("%.4f" % x for x in eu))

    # which interior cell boundaries are present on the boundary?
    hit, miss = [], []
    for u in inner:
        d = np.abs(eu - u).min() if len(eu) else 9.9
        (hit if d < 5e-4 else miss).append((u, d))
    print("  cell boundaries on a boundary node : %d / %d" % (len(hit), len(inner)))
    print("    hit  %s" % " ".join("%.4f(d=%.0fum)" % (u, d * 1e3) for u, d in hit))
    if miss:
        print("    miss %s" % " ".join("%.4f(nearest %.4f)" % (u, d) for u, d in miss))

    # the reverse question: every boundary node's distance to the cell grid
    unit = 1.0 / 43.87
    ku = inner / unit
    print("  cell boundaries in 43.87-unit coordinates: %s"
          % " ".join("%.2f" % x for x in ku))
    print("  boundary nodes in the same units: %s"
          % " ".join("%.2f" % (x / unit) for x in eu))
    print("  boundary-node residuals to integer units: max %.3f"
          % (np.abs(eu / unit - np.round(eu / unit)).max() if len(eu) else -1))
