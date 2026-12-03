"""Does MoI's trim-boundary chord height scale with the curve's own length?

    ./runtime/python.exe tests/_scratch/edge_sag.py [def] [top]

§119.3 read the second tolerance out of ``TessellateCurve`` -- ``L/1000``, a
*relative* chord height, 0.1% of the curve's arc length -- but never checked it
against the export.  If it is the real rule, every chord MoI lays on a CAD edge
should sit near that value no matter whether the edge is 184 mm or 9,572 mm long,
which is exactly what an absolute tolerance (12 deg, 6 mm) cannot do.

For each CAD edge this prints the arc length, MoI's chord count, the largest
chord sag measured against the curve itself, and the ratio to L/1000.  A ratio
clustering near 1 across two decades of length is the confirmation; the edges
where it does not cluster are the ones whose vertices come from a face interior
grid instead of the curve sampler.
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
TOP = int(sys.argv[2]) if len(sys.argv) > 2 else 30
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")

doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)

V = []
for line in open("D:/moi_capture/_oracle/hull4_moi.obj"):
    if line.startswith("v "):
        V.append([float(x) for x in line.split()[1:4]])
V = np.array(V)
V = np.stack([V[:, 0], -V[:, 2], V[:, 1]], axis=1)

KIND = {0: "line", 1: "circle", 2: "ellipse", 3: "hyperbola", 4: "parabola",
        5: "bezier", 6: "bspline", 7: "offset", 8: "other"}


def seg_dist(P, A, B):
    d = B - A
    L2 = float(d @ d)
    if L2 < 1e-18:
        return np.linalg.norm(P - A, axis=1)
    t = np.clip(((P - A) @ d) / L2, 0.0, 1.0)
    return np.linalg.norm(P - (A + t[:, None] * d), axis=1)


def nearest(curve, a, b, p):
    proj = GeomAPI_ProjectPointOnCurve(gp_Pnt(*map(float, p)), curve.Curve().Curve(), a, b)
    if proj.NbPoints():
        return float(proj.LowerDistance()), float(proj.LowerDistanceParameter())
    return 1e9, a


rows = []
for k in range(1, edges.Size() + 1):
    edge = TopoDS.Edge_s(edges.FindKey(k))
    curve = BRepAdaptor_Curve(edge)
    a, b = curve.FirstParameter(), curve.LastParameter()
    length = float(GCPnts_AbscissaPoint.Length_s(curve, a, b))
    if length < 50.0:
        continue
    ts = np.linspace(a, b, 401)
    pts = np.array([list(curve.Value(float(t)).Coord()) for t in ts])
    lo, hi = pts.min(axis=0) - 3.0, pts.max(axis=0) + 3.0
    idx = np.where(np.all((V > lo) & (V < hi), axis=1))[0]
    dmin = np.full(len(idx), np.inf)
    for i in range(len(pts) - 1):
        dmin = np.minimum(dmin, seg_dist(V[idx], pts[i], pts[i + 1]))
    params = []
    for i in idx[dmin < 2.0]:
        d, t = nearest(curve, a, b, V[i])
        if d < 1e-3:
            params.append(t)
    params = np.sort(np.asarray(params, float))
    arcs = np.asarray([float(GCPnts_AbscissaPoint.Length_s(curve, a, float(t))) for t in params])
    if len(arcs) < 2:
        continue
    keep = np.concatenate([[True], np.diff(arcs) > 5e-2])
    arcs, params = arcs[keep], params[keep]
    sags = []
    for i in range(len(params) - 1):
        ts2 = np.linspace(params[i], params[i + 1], 17)
        P0 = np.array(curve.Value(float(params[i])).Coord())
        P1 = np.array(curve.Value(float(params[i + 1])).Coord())
        mid = np.array([list(curve.Value(float(t)).Coord()) for t in ts2])
        sags.append(float(seg_dist(mid, P0, P1).max()))
    sags = np.asarray(sags)
    n_ours = None
    try:
        n_ours = len(C._edge_samples(edges.FindKey(k), 1, None))
    except Exception:
        pass
    rows.append(dict(k=k, kind=KIND.get(int(curve.GetType()), "?"), len=length,
                     n=len(arcs) - 1, sag_max=float(sags.max()),
                     sag_mean=float(sags.mean()), rel=length / 1000.0))

beat = [r for r in rows if r["n"] >= 3]
print("%d edges with >= 3 MoI chords\n" % len(beat))
print("edge kind      len_mm   n   sag_max  sag_mean   L/1000   max/rel  mean/rel")
for r in sorted(beat, key=lambda r: -r["len"])[:TOP]:
    print("%4d %-8s %8.1f %3d %9.3f %9.3f %8.3f %8.2f %9.2f"
          % (r["k"], r["kind"], r["len"], r["n"], r["sag_max"], r["sag_mean"],
             r["rel"], r["sag_max"] / r["rel"], r["sag_mean"] / r["rel"]))

ratios = np.asarray([r["sag_max"] / r["rel"] for r in beat])
print("\nsag_max / (L/1000):  n=%d  median %.3f  p10 %.3f  p90 %.3f  min %.3f  max %.3f"
      % (len(ratios), np.median(ratios), np.percentile(ratios, 10),
         np.percentile(ratios, 90), ratios.min(), ratios.max()))
