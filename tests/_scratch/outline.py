"""How far the mesh's *outline* sits from the CAD edges, ours against MoI's.

    python tests/_scratch/outline.py [def] [angle]

deviation.py measures triangles against the face they belong to, which cannot
see the boundary: a chord that cuts a corner of a wavy edge still has every
point of its interior on the surface, so the distance ruler reads zero while the
silhouette is 100 mm off.  Both tessellators spend columns on the edge they
share with the next face, and none of the numbers so far say whether those
columns buy anything.

For every CAD edge, this walks the chords each mesh lays along it and measures
how far the true curve strays from each chord.  Ours come from the same edge
samples the mesher uses; MoI's are found by projecting every OBJ vertex onto the
edge and keeping the ones that land on it, so a polygon edge running 300 mm
inside the face cannot be mistaken for a boundary chord.
"""
import os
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
MOI_OBJ = os.environ.get("FB_MOI_OBJ", "D:/moi_capture/_oracle/hull4_moi.obj")
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
extras = {}
counts, est = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, extras)
samples = {k: np.asarray(C._edge_samples(edges.FindKey(k), n, extras.get(k)), float)
           for k, n in counts.items()}

V, F = [], []
for line in open(MOI_OBJ):
    if line.startswith("v "):
        V.append([float(x) for x in line.split()[1:4]])
    elif line.startswith("f "):
        F.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
V = np.stack([[v[0] for v in V], [-v[2] for v in V], [v[1] for v in V]], axis=1)


def sag_along(curve, a, b, t0, t1, n=None):
    """Worst distance from the true curve between two parameters to the chord."""
    p0 = np.array(curve.Value(t0).Coord())
    p1 = np.array(curve.Value(t1).Coord())
    d = p1 - p0
    length = float(np.linalg.norm(d))
    if length < 1e-9:
        return 0.0, 0.0
    if n is None:
        # 25 mm per sample: a 9.5 m MoI chord needs ~400, a 50 mm one needs 13.
        n = int(np.clip(length / 25.0, 13, 401))
    ts = np.linspace(t0, t1, n)[1:-1]
    pts = np.array([list(curve.Value(float(t)).Coord()) for t in ts])
    rel = pts - p0
    along = np.clip(rel @ d / (length * length), 0.0, 1.0)
    off = np.linalg.norm(rel - along[:, None] * d, axis=1)
    return float(off.max()), length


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


def project(curve, a, b, ts0, pts0, p, window):
    """Nearest parameter to p on the adaptor curve, seeded by the coarse grid."""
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


FAILED = []


def exact(curve, a, b, p):
    """Exact nearest distance from p to the curve on [a, b].

    The ternary search above has a floor around 0.02-0.10 mm on a 9.5 m edge
    (18 iterations over a (b-a)/32 window), which is *above* the 0.05 mm we used
    to decide "this vertex is on the edge".  That made every long edge look like
    MoI put nothing on it (§114.3, §116.4); edge_bind.py showed 30 vertices on
    edge 72 at 0.0000 mm.  So MoI's vertices are bound with the exact solver.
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


rows = []
for k, pts in samples.items():
    edge = edges.FindKey(k)
    curve = BRepAdaptor_Curve(TopoDS.Edge_s(edge))
    a, b = curve.FirstParameter(), curve.LastParameter()
    ts0, pts0 = polyline(curve, a, b, 401)
    window = (b - a) / 400.0
    # Ours: the samples the mesher itself lays along this edge, in parameter
    # order, so no projection is needed to find the chord spans.
    ours_sag, ours_len, prev = 0.0, 0.0, None
    our_ts = []
    for p in pts:
        t, _ = project(curve, a, b, ts0, pts0, p, window)
        our_ts.append(t)
    our_ts = np.sort(np.asarray(our_ts))
    for i in range(len(our_ts) - 1):
        s_, ln = sag_along(curve, a, b, float(our_ts[i]), float(our_ts[i + 1]))
        ours_sag = max(ours_sag, s_)
        ours_len = max(ours_len, ln)
    # MoI: every OBJ vertex that lands on this edge, in parameter order.  Bound
    # exactly.  The old version kept vertices within 5 mm of a *sample point* and
    # then within 0.05 mm of a ternary-search minimum, both of which fail on a
    # 9.5 m edge: edge_bind.py finds 30 vertices at 0.0000 mm on edge 72 where
    # that ruler found 0.
    lo = pts0.min(axis=0) - 3.0
    hi = pts0.max(axis=0) + 3.0
    idx = np.where(np.all((V > lo) & (V < hi), axis=1))[0]
    dmin = np.full(len(idx), np.inf)
    for i in range(len(pts0) - 1):
        dmin = np.minimum(dmin, seg_dist(V[idx], pts0[i], pts0[i + 1]))
    moi_ts = []
    for i in idx[dmin < 2.0]:
        dist, t = exact(curve, a, b, V[i])
        if dist < 1e-3:
            moi_ts.append(t)
    moi_ts = np.sort(np.asarray(moi_ts))
    if len(moi_ts) > 1:
        gap = np.diff(moi_ts)
        moi_ts = moi_ts[np.concatenate([[True], gap > 1e-3])]
    moi_sag, moi_len = 0.0, 0.0
    for i in range(len(moi_ts) - 1):
        s_, ln = sag_along(curve, a, b, float(moi_ts[i]), float(moi_ts[i + 1]))
        moi_sag = max(moi_sag, s_)
        moi_len = max(moi_len, ln)
    rows.append((k, len(our_ts) - 1, ours_sag, ours_len,
                 max(len(moi_ts) - 1, 0), moi_sag, moi_len, len(moi_ts)))

rows.sort(key=lambda r: -r[2])
print("edge  ours: chords  worstSag  longest | MoI: chords  worstSag  longest")
for k, nc, s, ln, mnc, ms, mln, nv in rows[:24]:
    print("%4d   %4d  %7.2f  %7.0f  |  %4d  %7.2f  %7.0f"
          % (k, nc, s, ln, mnc, ms, mln))
ours = np.array([r[2] for r in rows])
print("\n%d edges.  ours worst %.2f  p90 %.2f  median %.2f"
      % (len(rows), ours.max(), np.percentile(ours, 90), np.median(ours)))
paired = [(r[2], r[5], r[1], r[4]) for r in rows if r[4] > 0]
if paired:
    o = np.array([p[0] for p in paired])
    m = np.array([p[1] for p in paired])
    print("%d carry MoI chords: ours worst %.2f p90 %.2f median %.2f |"
          " MoI worst %.2f p90 %.2f median %.2f"
          % (len(paired), o.max(), np.percentile(o, 90), np.median(o),
             m.max(), np.percentile(m, 90), np.median(m)))
    still = [r for r in rows if r[7] <= 1]
print("edges with at most one MoI vertex (%d): %s"
      % (len(still), " ".join("%d(%d chords, %.1f mm)"
                              % (r[0], r[1], r[2]) for r in still)))
print("chords on those edges: ours %d, MoI %d"
          % (sum(p[2] for p in paired), sum(p[3] for p in paired)))
