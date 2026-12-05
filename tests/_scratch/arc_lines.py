"""MoI's *interior* grid lines, in arc length -- not its trim samples.

    python tests/_scratch/arc_lines.py [def] [face ...]

arc_table.py put every MoI corner into arc length and got s = 0.0000 0.0222
0.0448 0.0678 0.0909 0.1104 0.1363 0.1818 0.2179 0.2727 0.3636 ... 1.0000 on
face 23.  Thirteen of those eighteen are k/11 (0.0909 = one eleventh, the
853 mm leaf), which is a clean equal-length base grid, but three are not:
0.1104 sits at 43% of its cell, 0.2179 at 40%.

Those three are not midpoints, and a midpoint k-d cannot produce them.  They are
not splits either: a strip face has only two v values, so *every* corner lies on
one of the two trim loops, and the loops' sample points have nothing to do with
the grid.  arc_table.py counted them because dropping collinear corners at 5
degrees does not remove a sample on a curved loop.

So classify each polygon edge by its parameter direction instead:

    |dv| > 10 |du| and |dv| > 0.3   -> a u line (constant u, spans v)
    |du| > 10 |dv| and |du| > 0.3   -> a v line

and keep only those.  What is left is the grid; the loops drop out.  Then
re-express each grid line in arc length and ask the dyadic question again.
"""
import json
import sys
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

N_SAMP = 8000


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


def dyadic_error(vals, N, depth=6):
    cand = set()
    for j in range(0, depth + 1):
        for k in range(0, N * (2 ** j) + 1):
            cand.add(k / float(N * (2 ** j)))
    cand = np.array(sorted(cand))
    return np.abs(vals[:, None] - cand[None, :]).min(1)


for n in WANT:
    surf = faces[n - 1][0]
    bb = surf.Surface().Surface().Bounds()
    u0, u1, v0, v1 = bb[0], bb[1], bb[2], bb[3]
    vmid = 0.5 * (v0 + v1)
    us = np.linspace(u0, u1, N_SAMP + 1)
    P = np.array([[surf.Value(float(u), float(vmid)).X(), surf.Value(float(u), float(vmid)).Y(),
                   surf.Value(float(u), float(vmid)).Z()] for u in us])
    L = np.linalg.norm(np.diff(P, axis=0), axis=1)
    cum = np.concatenate([[0.0], np.cumsum(L)])
    total = cum[-1]

    uline, vline = [], []
    spans_u, spans_v = [], []
    for i in np.where(owner == n - 1)[0]:
        ring = F[i]
        p = np.array([uv_of(surf, V[j]) for j in ring])
        if not np.all(np.isfinite(p)):
            continue
        for k in range(len(p)):
            a, b = p[k], p[(k + 1) % len(p)]
            du, dv = abs(a[0] - b[0]), abs(a[1] - b[1])
            if dv > 10 * du and dv > 0.3:
                uline.append(0.5 * (a[0] + b[0]))
                spans_v.append(dv)
            elif du > 10 * dv and du > 0.3:
                vline.append(0.5 * (a[1] + b[1]))
                spans_u.append(du)

    uu = dedupe(uline)
    ss = np.interp(uu, us, cum) / total if len(uu) else np.zeros(0)

    print("=" * 78)
    print("face %d  arc %.1f mm  |  u lines %d (from %d edges, v span %.2f-%.2f)"
          % (n, total, len(uu), len(uline),
             min(spans_v) if spans_v else 0, max(spans_v) if spans_v else 0))
    print("  u : " + " ".join("%.4f" % x for x in uu))
    print("  s : " + " ".join("%.4f" % x for x in ss))
    print("  mm: " + " ".join("%.1f" % (x * total) for x in ss))
    print("  ds: " + " ".join("%.4f" % x for x in np.diff(ss)))
    if len(ss) > 2:
        best = None
        for N in range(4, 33):
            e = dyadic_error(ss, N, 6)
            if best is None or e.max() < best[1]:
                best = (N, e.max(), e.mean())
        print("  best dyadic: N=%d  max %.5f  mean %.5f" % best)
        for N in (4, 5, 6, 7, 8, 9, 10, 11, 12, 14, 16):
            e = dyadic_error(ss, N, 6)
            print("     N=%2d  max %.5f  mean %.5f  over 0.003: %d/%d"
                  % (N, e.max(), e.mean(), int((e > 0.003).sum()), len(e)))
    if len(vline) > 2:
        vv = dedupe(vline)
        print("  v lines %d : " % len(vv) + " ".join("%.4f" % x for x in vv))
