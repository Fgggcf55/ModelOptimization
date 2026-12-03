"""Is MoI's boundary step just the local cell size?

    ./runtime/python.exe tests/_scratch/edge_cells.py [def] [angle] [top]

edge_cols.py found 295 chords' worth of difference, and on a straight 1,575 mm edge
(edge 57) MoI lays 13 equal cells of 121.4 mm with a half cell at each end -- a
stride, not a curvature rule.  A line has no sag, so the only thing that can set
121.4 is the size of the cells next to it.  This probe measures, for every vertex
MoI puts on a CAD edge, the median longest edge of the triangles using it, and
compares that to the gap along the edge.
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
TOP = int(sys.argv[3]) if len(sys.argv) > 3 else 10
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, _ = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, {})

V, F = [], []
for line in open("D:/moi_capture/_oracle/hull4_moi.obj"):
    if line.startswith("v "):
        V.append([float(x) for x in line.split()[1:4]])
    elif line.startswith("f "):
        F.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
V = np.stack([[v[0] for v in V], [-v[2] for v in V], [v[1] for v in V]], axis=1)

# longest edge of every triangle, and which vertices it touches
tri_span = np.zeros(len(F))
for i, f in enumerate(F):
    p = V[f]
    tri_span[i] = max(np.linalg.norm(p[a] - p[b]) for a in range(len(f)) for b in range(a + 1, len(f)))
incident = [[] for _ in range(len(V))]
for i, f in enumerate(F):
    for v in f:
        incident[v].append(i)


def seg_dist(P, A, B):
    d = B - A
    L2 = float(d @ d)
    if L2 < 1e-18:
        return np.linalg.norm(P - A, axis=1)
    t = np.clip(((P - A) @ d) / L2, 0.0, 1.0)
    return np.linalg.norm(P - (A + t[:, None] * d), axis=1)


def nearest(curve, a, b, p):
    try:
        proj = GeomAPI_ProjectPointOnCurve(gp_Pnt(*map(float, p)), curve.Curve().Curve(), a, b)
        if proj.NbPoints():
            return float(proj.LowerDistance()), float(proj.LowerDistanceParameter())
    except Exception:
        pass
    ts = np.linspace(a, b, 1001)
    pts = np.array([list(curve.Value(float(t)).Coord()) for t in ts])
    j = int(np.argmin(np.linalg.norm(pts - p, axis=1)))
    lo, hi = ts[max(j - 2, 0)], ts[min(j + 2, len(ts) - 1)]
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
for k in range(1, edges.Size() + 1):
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
            span = float(np.median([tri_span[j] for j in incident[i]]))
            bound.append((arc, span))
    if len(bound) < 3:
        continue
    bound.sort()
    arcs = np.asarray([p[0] for p in bound])
    keep = np.concatenate([[True], np.diff(arcs) > 5e-2])
    arcs = arcs[keep]
    spans = np.asarray([p[1] for p in bound])[keep]
    if len(arcs) < 3:
        continue
    gaps = np.diff(arcs)
    rows.append({
        "k": k, "len": length, "n": len(arcs),
        "gap": float(np.median(gaps)), "span": float(np.median(spans)),
        "ours": max(len(C._edge_samples(edges.FindKey(k), counts.get(k, 1), None)) - 1, 0),
    })

print("edge  len_mm   MoI_n  med_gap  med_triSpan  span/gap   ours_step")
for r in sorted(rows, key=lambda r: -r["len"])[:TOP]:
    print("%4d  %8.1f  %5d  %7.1f  %11.1f  %8.2f  %9.1f"
          % (r["k"], r["len"], r["n"], r["gap"], r["span"], r["span"] / r["gap"],
             r["len"] / max(r["ours"], 1)))

ratio = np.array([r["span"] / r["gap"] for r in rows])
print("\n%d edges with >=3 bound vertices: span/gap median %.2f, p10 %.2f, p90 %.2f"
      % (len(rows), np.median(ratio), np.percentile(ratio, 10), np.percentile(ratio, 90)))
gap = np.array([r["gap"] for r in rows])
span = np.array([r["span"] for r in rows])
print("median gap %.1f mm, median triangle span %.1f mm, corr %.2f"
      % (np.median(gap), np.median(span), float(np.corrcoef(gap, span)[0, 1])))
