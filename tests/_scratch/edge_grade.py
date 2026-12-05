"""Where MoI puts its boundary points, and what a given count buys.

    python tests/_scratch/edge_grade.py [def] [angle] [key ...]

outline.py reports the worst chord sag per edge; this one reports the placement
behind it.  The question it answers came out of that table: on edge 98 MoI lays
13 chords and measures 16.40 mm, we lay 15 and measure 19.58.  Fewer chords with
a smaller error means the points are not in the same places, and the placement
rule -- not the count -- is what is being read here.

Three rules are compared against MoI's own vertices, all in arc length along the
edge so the numbers are millimetres rather than parameters:

  equal arc    _parameters(curve, n) -- what ``_edge_samples`` does today
  equal param  np.linspace over the edge's own parameter span
  sag budget   greedy: take the longest chord whose sag stays inside the budget,
               i.e. the smallest count that holds a given chord error

The last column is the one that matters: if a sag-driven set reaches MoI's error
with MoI's count, the plate's remaining +6 columns are a placement problem and
not a gate conflict.
"""
import sys

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np
from pathlib import Path

from forgebridge import cad_cells as C, cad_source
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.GCPnts import GCPnts_AbscissaPoint
from OCP.GeomAPI import GeomAPI_ProjectPointOnCurve
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.gp import gp_Pnt
from OCP.TopoDS import TopoDS

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
WANT = [int(x) for x in sys.argv[3:]] or [72, 80, 98, 70, 100, 73, 95, 77, 89]

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
extras = {}
counts, est = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, extras)


def arc_at(curve, a, t):
    return float(GCPnts_AbscissaPoint.Length_s(curve, a, float(t)))


def sag(curve, t0, t1, n=17):
    """Worst distance from the curve to the chord t0..t1."""
    p0 = np.array(curve.Value(float(t0)).Coord())
    p1 = np.array(curve.Value(float(t1)).Coord())
    d = p1 - p0
    length = float(np.linalg.norm(d))
    if length < 1e-9:
        return 0.0
    ts = np.linspace(t0, t1, n)[1:-1]
    pts = np.array([list(curve.Value(float(t)).Coord()) for t in ts])
    rel = pts - p0
    along = np.clip(rel @ d / (length * length), 0.0, 1.0)
    return float(np.linalg.norm(rel - along[:, None] * d, axis=1).max())


def worst(curve, ts):
    return max([sag(curve, a, b) for a, b in zip(ts[:-1], ts[1:])] or [0.0])


def greedy(curve, a, b, budget, tol=1e-4):
    """Longest chord that holds ``budget``, repeated: fewest points for a ruler."""
    ts = [a]
    t = a
    steps = 0
    while t < b - (b - a) * 1e-9 and steps < 400:
        steps += 1
        lo, hi = t, b
        # The sag rises with chord length; bisect the largest acceptable t1.
        if sag(curve, t, b) <= budget:
            ts.append(b)
            break
        for _ in range(40):
            mid = 0.5 * (lo + hi)
            if sag(curve, t, mid) <= budget:
                lo = mid
            else:
                hi = mid
            if hi - lo < (b - a) * tol:
                break
        if lo <= t + (b - a) * 1e-6:
            break
        ts.append(lo)
        t = lo
    if ts[-1] < b:
        ts.append(b)
    return np.asarray(ts)


def graded(curve, a, b, n, ratio, rounds=24):
    """Equal-arc start, then equalise the chord sag inside a width band.

    For a chord of length h on a curve of curvature k the sag is k*h*h/8, so the
    length that lands on a common target scales as 1/sqrt(k).  Iterating that
    fixed point pushes points into the tight end without ever letting a chord
    leave [mean/ratio, mean*ratio] -- the band is what keeps the *interior* cells
    from turning into 2 m strips while the outline is being fixed.
    """
    ts = np.array(C._parameters(curve, n, a, b), float)
    for _ in range(rounds):
        h = np.diff(ts)
        k = np.array([sag(curve, t0, t1) / max(dd * dd, 1e-12)
                      for t0, t1, dd in zip(ts[:-1], ts[1:], h)])
        if np.all(k <= 0.0):
            break
        want = 1.0 / np.sqrt(np.maximum(k, k.max() * 1e-3))
        want = want / want.mean()
        want = np.clip(want, 1.0 / ratio, float(ratio))
        want = want / want.sum()
        # Arc length is not the parameter, so aim in arc and convert back.
        arcs = np.array([0.0] + [arc_at(curve, a, t) for t in ts[1:]])
        total = arcs[-1]
        target = np.concatenate([[0.0], np.cumsum(want) * total])
        new = np.interp(target, arcs, ts)
        if np.max(np.abs(new - ts)) < (b - a) * 1e-6:
            ts = new
            break
        ts = new
    ts[0], ts[-1] = a, b
    return ts


# MoI's vertices: the same binding outline.py uses, exact projection only.
V = []
for line in open("D:/moi_capture/_oracle/hull4_moi.obj"):
    if line.startswith("v "):
        V.append([float(x) for x in line.split()[1:4]])
V = np.stack([[v[0] for v in V], [-v[2] for v in V], [v[1] for v in V]], axis=1)


def moi_ts(curve, a, b):
    ts0 = np.linspace(a, b, 401)
    pts0 = np.array([list(curve.Value(float(t)).Coord()) for t in ts0])
    lo = pts0.min(axis=0) - 3.0
    hi = pts0.max(axis=0) + 3.0
    idx = np.where(np.all((V > lo) & (V < hi), axis=1))[0]
    dmin = np.full(len(idx), np.inf)
    for i in range(len(pts0) - 1):
        A, B = pts0[i], pts0[i + 1]
        d = B - A
        L2 = float(d @ d)
        t = np.clip(((V[idx] - A) @ d) / max(L2, 1e-18), 0.0, 1.0)
        dmin = np.minimum(dmin, np.linalg.norm(V[idx] - (A + t[:, None] * d), axis=1))
    out = []
    for i in idx[dmin < 2.0]:
        proj = GeomAPI_ProjectPointOnCurve(
            gp_Pnt(*[float(x) for x in V[i]]), curve.Curve().Curve(), a, b)
        if proj.NbPoints() and proj.LowerDistance() < 1e-3:
            out.append(float(proj.LowerDistanceParameter()))
    out = np.sort(np.asarray(out))
    if len(out) > 1:
        out = out[np.concatenate([[True], np.diff(out) > 1e-3])]
    return out


print("%5s %8s %5s %7s %7s   %s"
      % ("edge", "len mm", "n", "worst", "longest", "gaps in mm"))
for key in WANT:
    edge = edges.FindKey(key)
    curve = BRepAdaptor_Curve(TopoDS.Edge_s(edge))
    a, b = curve.FirstParameter(), curve.LastParameter()
    length = arc_at(curve, a, b)
    mt = moi_ts(curve, a, b)
    if len(mt) > 1:
        arcs = [arc_at(curve, a, t) for t in mt]
        gaps = np.diff(arcs)
        print("%5d %8.1f %5d %7.2f %7.0f   MoI %s"
              % (key, length, len(mt) - 1, worst(curve, mt), gaps.max(),
                 "/".join("%.0f" % g for g in gaps)))
    for n in (13, 15, 21):
        ts = C._parameters(curve, n, a, b)
        arcs = [arc_at(curve, a, t) for t in ts]
        gaps = np.diff(arcs)
        print("%5s %8s %5d %7.2f %7.0f   eq-arc %s"
              % ("", "", n, worst(curve, ts), gaps.max(),
                 "/".join("%.0f" % g for g in gaps)))
    for budget in (15.0, 20.0):
        ts = greedy(curve, a, b, budget)
        arcs = [arc_at(curve, a, t) for t in ts]
        gaps = np.diff(arcs)
        print("%5s %8s %5d %7.2f %7.0f   sag<=%.0f %s"
              % ("", "", len(ts) - 1, worst(curve, ts), gaps.max(), budget,
                 "/".join("%.0f" % g for g in gaps)))
    for n, ratio in ((13, 2.0), (15, 2.0), (16, 2.0), (17, 2.0), (16, 3.0)):
        ts = graded(curve, a, b, n, ratio)
        arcs = [arc_at(curve, a, t) for t in ts]
        gaps = np.diff(arcs)
        print("%5s %8s %5d %7.2f %7.0f   grad%.0f %s"
              % ("", "", n, worst(curve, ts), gaps.max(), ratio,
                 "/".join("%.0f" % g for g in gaps)))
