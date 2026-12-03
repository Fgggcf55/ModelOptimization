"""Are MoI's boundary vertices duplicated per face, or shared?

    ./runtime/python.exe tests/_scratch/edge_dup.py [def] [edge,edge,...]

edge_cols.py shows edge 13 carrying pairs of vertices 3.1 mm apart at a regular
199.5 / 202.6 mm pitch.  Two readings:

  1. one sampler, irregular: two phases would be a coincidence
  2. two samplers, one per adjacent face: each face discretises the shared trim
     edge for itself and the export keeps both copies

The second one is testable without any new evidence: if the OBJ's vertex list
holds two entries at nearly the same point, and the polygons that use them are
disjoint (different faces), then MoI welds nothing and its boundary chord count
is inflated by construction.  This probe prints, for each requested CAD edge,
the bound vertices in arc order with the OBJ polygons that reference them.
"""
import sys

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np
from pathlib import Path

from forgebridge import cad_source
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.GCPnts import GCPnts_AbscissaPoint
from OCP.GeomAPI import GeomAPI_ProjectPointOnCurve
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.gp import gp_Pnt
from OCP.TopoDS import TopoDS


def near_pairs(P, tol):
    """Pairs of points closer than tol (brute force; the OBJ has ~1k points)."""
    out = []
    for i in range(len(P) - 1):
        d = np.linalg.norm(P[i + 1:] - P[i], axis=1)
        for j in np.where(d < tol)[0]:
            out.append((i, i + 1 + int(j)))
    return np.asarray(out, dtype=int).reshape(-1, 2)

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
WANT = [int(s) for s in (sys.argv[2] if len(sys.argv) > 2 else "13,1").split(",") if s.strip()]
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")

doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
from forgebridge import cad_cells as C

faces, edges = C._faces(shape, tolerant=True)

V, F = [], []
for line in open("D:/moi_capture/_oracle/hull4_moi.obj"):
    if line.startswith("v "):
        V.append([float(x) for x in line.split()[1:4]])
    elif line.startswith("f "):
        F.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
V = np.array(V)
V = np.stack([V[:, 0], -V[:, 2], V[:, 1]], axis=1)
print("obj: %d vertices, %d polygons" % (len(V), len(F)))

# --- global near-duplicate census -------------------------------------------------
print("vertex pairs closer than 0.05 mm: %d" % len(near_pairs(V, 5e-2)))
for tol in (0.5, 1.0, 5.0):
    p = near_pairs(V, tol)
    print("  closer than %4.1f mm: %4d pairs  (unique verts involved %d)"
          % (tol, len(p), len(np.unique(p)) if len(p) else 0))

# --- who uses each vertex ---------------------------------------------------------
users = {}
for fi, poly in enumerate(F):
    for vi in set(int(x) for x in poly):
        users.setdefault(vi, []).append(fi)


def nearest(curve, a, b, p):
    proj = GeomAPI_ProjectPointOnCurve(gp_Pnt(*map(float, p)), curve.Curve().Curve(), a, b)
    if proj.NbPoints():
        return float(proj.LowerDistance()), float(proj.LowerDistanceParameter())
    return 1e9, a


def seg_dist(P, A, B):
    d = B - A
    L2 = float(d @ d)
    if L2 < 1e-18:
        return np.linalg.norm(P - A, axis=1)
    t = np.clip(((P - A) @ d) / L2, 0.0, 1.0)
    return np.linalg.norm(P - (A + t[:, None] * d), axis=1)


for k in WANT:
    edge = TopoDS.Edge_s(edges.FindKey(k))
    curve = BRepAdaptor_Curve(edge)
    a, b = curve.FirstParameter(), curve.LastParameter()
    length = float(GCPnts_AbscissaPoint.Length_s(curve, a, b))
    ts = np.linspace(a, b, 401)
    pts = np.array([list(curve.Value(float(t)).Coord()) for t in ts])
    lo, hi = pts.min(axis=0) - 3.0, pts.max(axis=0) + 3.0
    idx = np.where(np.all((V > lo) & (V < hi), axis=1))[0]
    dmin = np.full(len(idx), np.inf)
    for i in range(len(pts) - 1):
        dmin = np.minimum(dmin, seg_dist(V[idx], pts[i], pts[i + 1]))
    bound = []
    for i in idx[dmin < 2.0]:
        d, t = nearest(curve, a, b, V[i])
        if d < 1e-3:
            arc = float(GCPnts_AbscissaPoint.Length_s(curve, a, float(t)))
            bound.append((arc, int(i)))
    bound.sort()
    merged = []
    for arc, vi in bound:
        if merged and abs(arc - merged[-1][0]) < 5e-2:
            continue
        merged.append((arc, vi))
    print("\nedge %d   len %.1f mm   %d bound vertices" % (k, length, len(merged)))
    print("  arc     vertex  polys(face?)  nearest poly centroid")
    prev = None
    for arc, vi in merged:
        polys = users.get(vi, [])
        cen = []
        for fi in polys[:3]:
            cen.append(V[list(F[fi])].mean(axis=0))
        gap = "" if prev is None else "%7.2f" % (arc - prev)
        print("  %7.2f %6d  %3d  %s  gap %s"
              % (arc, vi, len(polys),
                 " ".join("%.0f,%.0f,%.0f" % tuple(c) for c in cen), gap))
        prev = arc
