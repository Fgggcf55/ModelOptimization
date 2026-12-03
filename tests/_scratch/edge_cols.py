"""Where the 339 missing boundary chords are, edge by edge and face by face.

    ./runtime/python.exe tests/_scratch/edge_cols.py [def] [angle] [top]

§117 measured: MoI lays 1,203 chords along the CAD edges, we lay 864, and on three
straight 1,484 mm edges we lay 1 chord where it lays 6-11.  A straight edge has no
tangent turn, so our `_curve_count` returns 1 by rule; MoI's count therefore comes
from something other than the 12 deg limit.  This probe splits the deficit by
edge, by curve kind and by face, and prints the arc-length gaps between MoI's
vertices on the longest edges -- uniform gaps mean a step size, clustered gaps
mean the face grids projected onto the edge.
"""
import os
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
TOP = int(sys.argv[3]) if len(sys.argv) > 3 else 14
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, _ = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, {})

V = []
for line in open("D:/moi_capture/_oracle/hull4_moi.obj"):
    if line.startswith("v "):
        V.append([float(x) for x in line.split()[1:4]])
V = np.stack([[v[0] for v in V], [-v[2] for v in V], [v[1] for v in V]], axis=1)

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
    params = []
    for i in idx[dmin < 2.0]:
        d, t = nearest(curve, a, b, V[i])
        if d < 1e-3:
            params.append(t)
    params = np.sort(np.asarray(params, float))
    # arc length of each bound vertex, then merge copies closer than 0.05 mm:
    # the OBJ carries 23 duplicate vertices, and outline.py's old dedupe worked in
    # parameter space (1e-3 of the span = 9.5 mm on a plate edge), which swallowed
    # real neighbours.
    arcs = np.asarray([float(GCPnts_AbscissaPoint.Length_s(curve, a, float(t))) for t in params])
    if len(arcs):
        keep = np.concatenate([[True], np.diff(arcs) > 5e-2])
        arcs = arcs[keep]
    try:
        n_our = len(C._edge_samples(edges.FindKey(k), counts.get(k, 1), None))
    except Exception:
        n_our = counts.get(k, 1) + 1
    rows.append({
        "k": k,
        "kind": KIND.get(int(curve.GetType()), "?"),
        "len": length,
        "ours": max(n_our - 1, 0),
        "moi": max(len(arcs) - 1, 0),
        "n_ours": n_our,
        "n_moi": len(arcs),
        "arcs": arcs,
    })

tot_o = sum(r["ours"] for r in rows)
tot_m = sum(r["moi"] for r in rows)
print("%d edges.  chords: ours %d, MoI %d, deficit %d" % (len(rows), tot_o, tot_m, tot_m - tot_o))
print("\nby kind")
print("kind      edges   ours    MoI    ours/edge  MoI/edge")
for kind in ("line", "circle", "bspline", "bezier", "other"):
    sel = [r for r in rows if r["kind"] == kind]
    if not sel:
        continue
    print("%-8s  %5d  %5d  %5d  %9.2f  %8.2f"
          % (kind, len(sel), sum(r["ours"] for r in sel), sum(r["moi"] for r in sel),
             sum(r["ours"] for r in sel) / len(sel), sum(r["moi"] for r in sel) / len(sel)))

print("\nper-edge deficit (top %d)" % TOP)
print("edge  kind      len_mm   ours  MoI   diff   ours_step  MoI_step")
for r in sorted(rows, key=lambda r: r["ours"] - r["moi"])[:TOP]:
    print("%4d  %-8s %8.1f  %5d %4d  %5d  %9.1f  %8.1f"
          % (r["k"], r["kind"], r["len"], r["ours"], r["moi"], r["ours"] - r["moi"],
             r["len"] / max(r["ours"], 1), r["len"] / max(r["moi"], 1)))

print("\nper-face deficit (top %d)" % TOP)
face_rows = []
for ti, (surf, bounds, reverse, loops, sides) in enumerate(faces):
    keys = sorted({k for loop in loops for k, _ in loop})
    mine = sum(next(r for r in rows if r["k"] == k)["ours"] for k in keys)
    theirs = sum(next(r for r in rows if r["k"] == k)["moi"] for k in keys)
    face_rows.append((ti + 1, len(keys), mine, theirs, "grid" if sides else "trim"))
print("face  edges  ours  MoI  diff  kind")
for f, ne, mine, theirs, kind in sorted(face_rows, key=lambda t: t[2] - t[3])[:TOP]:
    print("%4d  %5d  %4d %4d  %5d  %s" % (f, ne, mine, theirs, mine - theirs, kind))

print("\ngap uniformity on MoI's vertices (longest 8 edges with >= 4 chords)")
print("edge   len_mm   n   min_gap  mean_gap  max_gap   cv")
for r in sorted([r for r in rows if r["n_moi"] >= 5], key=lambda r: -r["len"])[:8]:
    gaps = np.diff(r["arcs"])
    print("%4d  %8.1f  %3d  %7.1f  %8.1f  %7.1f  %5.3f"
          % (r["k"], r["len"], len(r["arcs"]), gaps.min(), gaps.mean(), gaps.max(),
             gaps.std() / max(gaps.mean(), 1e-9)))

want = os.environ.get("EDGES")
if want:
    for k in [int(s) for s in want.split(",") if s.strip()]:
        r = next((r for r in rows if r["k"] == k), None)
        if r is None:
            print("\nedge %d missing" % k)
            continue
        gaps = np.diff(r["arcs"])
        print("\nedge %d  %s  len %.1f  ours %d  MoI %d" % (k, r["kind"], r["len"], r["ours"], r["moi"]))
        print("  MoI arcs: " + " ".join("%.1f" % a for a in r["arcs"]))
        print("  gaps    : " + " ".join("%.1f" % g for g in gaps))
