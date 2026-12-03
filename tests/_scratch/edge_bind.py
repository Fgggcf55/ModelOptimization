"""Bind MoI's mesh vertices to CAD edges *exactly*, to test whether outline.py lied.

    ./runtime/python.exe tests/_scratch/edge_bind.py [def] [angle]

`outline.py` said MoI puts zero vertices on the four 9.5 m plate edges (70/72/80/100).
It decided that by projecting each OBJ vertex onto the edge with a ternary search
inside a window of (b-a)/32 and keeping the ones landing within 0.05 mm.  Both
steps are suspect on a 9.5 m edge:

  * the ternary search only proves the minimum inside one window, and 18
    iterations shrink a 0.3-wide param window to ~2e-4, i.e. ~0.2 mm of space;
  * 0.05 mm is tighter than that resolution, so a vertex that *is* on the edge
    could still be reported as off it.

This probe uses GeomAPI_ProjectPointOnCurve (exact, no window) on every vertex,
after a segment-distance prefilter, and reports the distance histogram per edge.
It also reruns the old ruler on the same vertices so the two numbers sit side by
side.  If the min distance on 70/72/80/100 is still millimetres, the 0-vertex
reading is real and §116.4's possibility 1 is dead.
"""
import sys

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np
from pathlib import Path

from forgebridge import cad_cells as C, cad_source
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.GeomAPI import GeomAPI_ProjectPointOnCurve
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.gp import gp_Pnt
from OCP.TopoDS import TopoDS

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, {})

V = []
F = []
for line in open("D:/moi_capture/_oracle/hull4_moi.obj"):
    if line.startswith("v "):
        V.append([float(x) for x in line.split()[1:4]])
    elif line.startswith("f "):
        F.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
V = np.stack([[v[0] for v in V], [-v[2] for v in V], [v[1] for v in V]], axis=1)


def seg_dist(P, A, B):
    d = B - A
    L2 = float(d @ d)
    if L2 < 1e-18:
        return np.linalg.norm(P - A, axis=1)
    t = np.clip(((P - A) @ d) / L2, 0.0, 1.0)
    return np.linalg.norm(P - (A + t[:, None] * d), axis=1)


def polyline(curve, a, b, n):
    ts = np.linspace(a, b, n)
    return ts, np.array([list(curve.Value(float(t)).Coord()) for t in ts])


FAILED = []


def exact(curve, a, b, p):
    """Exact nearest distance from p to the curve restricted to [a, b].

    A few edges hand back a null Geom_Curve (adaptor-only), so fall back to a
    dense sample plus ternary refinement; that resolves ~1e-6 mm, far below any
    of the thresholds compared here.
    """
    try:
        proj = GeomAPI_ProjectPointOnCurve(gp_Pnt(float(p[0]), float(p[1]), float(p[2])),
                                           curve.Curve().Curve(), a, b)
        if proj.NbPoints():
            return float(proj.LowerDistance()), float(proj.LowerDistanceParameter())
    except Exception:
        pass
    FAILED.append(1)
    ts = np.linspace(a, b, 1001)
    pts = np.array([list(curve.Value(float(t)).Coord()) for t in ts])
    j = int(np.argmin(np.linalg.norm(pts - p, axis=1)))
    lo = ts[max(j - 2, 0)]
    hi = ts[min(j + 2, len(ts) - 1)]
    for _ in range(60):
        m1 = lo + (hi - lo) / 3.0
        m2 = hi - (hi - lo) / 3.0
        d1 = np.linalg.norm(np.array(curve.Value(float(m1)).Coord()) - p)
        d2 = np.linalg.norm(np.array(curve.Value(float(m2)).Coord()) - p)
        if d1 < d2:
            hi = m2
        else:
            lo = m1
    t = 0.5 * (lo + hi)
    return float(np.linalg.norm(np.array(curve.Value(float(t)).Coord()) - p)), t


def old_project(curve, a, b, ts0, pts0, p, window):
    """The ruler outline.py used: ternary search inside one window."""
    best = float(ts0[int(np.argmin(np.linalg.norm(pts0 - p, axis=1)))])
    lo = max(a, best - window)
    hi = min(b, best + window)
    for _ in range(18):
        m1 = lo + (hi - lo) / 3.0
        m2 = hi - (hi - lo) / 3.0
        d1 = np.linalg.norm(np.array(curve.Value(float(m1)).Coord()) - p)
        d2 = np.linalg.norm(np.array(curve.Value(float(m2)).Coord()) - p)
        if d1 < d2:
            hi = m2
        else:
            lo = m1
    t = 0.5 * (lo + hi)
    return t, float(np.linalg.norm(np.array(curve.Value(float(t)).Coord()) - p))


rows = []
detail = {}
for k in sorted(counts):
    edge = edges.FindKey(k)
    curve = BRepAdaptor_Curve(TopoDS.Edge_s(edge))
    a, b = curve.FirstParameter(), curve.LastParameter()
    ts0, pts0 = polyline(curve, a, b, 257)
    lo = pts0.min(axis=0) - 3.0
    hi = pts0.max(axis=0) + 3.0
    box = np.all((V > lo) & (V < hi), axis=1)
    idx = np.where(box)[0]
    if len(idx) == 0:
        continue
    dmin = np.full(len(idx), np.inf)
    for i in range(len(ts0) - 1):
        dmin = np.minimum(dmin, seg_dist(V[idx], pts0[i], pts0[i + 1]))
    cand = idx[dmin < 2.0]
    if len(cand) == 0:
        rows.append((k, (ts0[-1] - ts0[0]) * 0 + float(np.linalg.norm(pts0[-1] - pts0[0])),
                     0, 0, 0, 0, np.inf, 0, 0.0))
        continue
    ex, ex_t, old_d = [], [], []
    for i in cand:
        e, t = exact(curve, a, b, V[i])
        _, od = old_project(curve, a, b, ts0, pts0, V[i], (b - a) / 32.0)
        ex.append(e)
        ex_t.append(t)
        old_d.append(od)
    ex = np.array(ex)
    old_d = np.array(old_d)
    # arc length of the edge, from the polyline
    length = float(np.linalg.norm(np.diff(pts0, axis=0), axis=1).sum())
    n1 = int((ex < 1e-3).sum())
    n2 = int((ex < 1e-2).sum())
    n3 = int((ex < 1e-1).sum())
    n4 = int((ex < 1.0).sum())
    rows.append((k, length, n1, n2, n3, n4, float(ex.min()), len(cand), float(old_d.min())))
    if n4:
        keep = np.argsort(ex)[:40]
        detail[k] = [(float(ex[j]), float(old_d[j]), tuple(V[cand[j]])) for j in keep]

rows.sort(key=lambda r: -r[1])
print("edge   len_mm   nV@1um  @10um  @0.1mm  @1mm   min_mm   cand  oldMin_mm  chords@1um")
for k, length, n1, n2, n3, n4, mn, nc, om in rows:
    if length < 300 and n1 == 0:
        continue
    print("%4d  %8.1f   %4d  %5d  %6d  %5d  %8.4f  %5d  %8.4f  %5d"
          % (k, length, n1, n2, n3, n4, mn, nc, om, max(n1 - 1, 0)))

tot1 = sum(r[2] for r in rows)
tot2 = sum(r[3] for r in rows)
tot4 = sum(r[5] for r in rows)
print("\n%d edges.  vertices within 1um: %d, 10um: %d, 1mm: %d" % (len(rows), tot1, tot2, tot4))
lies = [(r[0], r[8] - r[6]) for r in rows if r[6] < 0.05 and r[8] > 0.05]
print("edges where old ruler would reject a vertex that is actually on it: %d %s"
      % (len(lies), " ".join("%d(+%.3fmm)" % (k, g) for k, g in lies[:12])))
worst = max(((r[0], r[8] - r[6]) for r in rows), key=lambda t: t[1])
print("worst old-vs-exact gap: edge %d, %.4f mm" % worst)

for k in (70, 72, 80, 100, 98):
    if k in detail:
        print("\nedge %d, nearest 6 MoI vertices (exact_mm, old_mm, xyz):" % k)
        for e, od, p in detail[k][:6]:
            print("   %9.4f  %9.4f   %.2f %.2f %.2f" % (e, od, p[0], p[1], p[2]))
    elif any(r[0] == k for r in rows):
        r = [r for r in rows if r[0] == k][0]
        print("\nedge %d: no vertex within 2 mm of the curve (min %.3f mm over %d candidates)"
              % (k, r[6], r[7]))
    else:
        print("\nedge %d: no OBJ vertex inside its bounding box + 3 mm" % k)
