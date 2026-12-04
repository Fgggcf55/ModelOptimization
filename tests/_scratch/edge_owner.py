"""Does MoI put the same points on a shared edge from both sides -- and if so, whose?

    python tests/_scratch/edge_owner.py [def] [angle] [edge,edge,...]

Round 25 (charter 24') has one design question before any code moves: when face A
and face B both sit on a CAD edge, whose column positions does that edge carry?
`06` §140.3 measured that face 12's nine u values are the *mid-line* equal-arc
set, not what equal-arc along the edge gives (0.1294 vs 0.1250 in parameter,
7.4 mm in space).  So the two are distinguishable, and the answer decides whether
"one face owns the edge" is a rule MoI has or a rule we would be inventing.

Method: take every MoI vertex within TOL of the edge curve, mark which faces'
polygons use it, sort by arc length along the edge, cluster at CLUSTER mm, and
report each cluster's claimants.  A cluster claimed by both faces is a shared
sample; two clusters a millimetre apart, one per face, are a crack.

The same table prints our own sample count per edge, so the counts can be read
against MoI's cluster count.
"""
import json
import sys

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np
from pathlib import Path

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.TopoDS import TopoDS
from OCP.GeomAPI import GeomAPI_ProjectPointOnCurve
from OCP.GCPnts import GCPnts_AbscissaPoint
from OCP.gp import gp_Pnt

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
WANT = [int(x) for x in sys.argv[3].split(",")] if len(sys.argv) > 3 and not sys.argv[3].startswith("-") else None
TOL = 0.05
CLUSTER = 0.6
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, {})

# --- MoI polygons, per face --------------------------------------------------
V, F = [], []
for line in open("D:/moi_capture/_oracle/hull4_moi.obj", encoding="utf-8", errors="ignore"):
    if line.startswith("v "):
        V.append([float(x) for x in line.split()[1:4]])
    elif line.startswith("f "):
        F.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
V = np.array(V)
V = np.stack([V[:, 0], -V[:, 2], V[:, 1]], axis=1)
owner = np.array(json.loads(
    Path("tests/_scratch/_out/moi_owner.json").read_text())["owner"])

claim = {}
for i, f in enumerate(F):
    for vi in f:
        claim.setdefault(int(vi), set()).add(int(owner[i]))

users = {}
kinds = {}
for ti, (surf, bounds, rev, loops, sides) in enumerate(faces):
    kinds[ti] = "grid" if sides else ("trim" if sides is None else "plane")
    keys = set()
    if sides:
        for axis, pair in ((0, (2, 3)), (1, (0, 1))):
            for side in pair:
                for key, _ in sides[side]["segs"]:
                    keys.add(key)
    else:
        for loop in loops or ():
            for key, _ in loop:
                keys.add(key)
    for key in keys:
        users.setdefault(key, []).append(ti)

print("def %d, angle %.1f deg, tol %.2f mm, cluster %.2f mm" % (IDENT, ANGLE, TOL, CLUSTER))
print("%4s %5s %-9s %4s %4s %5s %5s %8s %8s"
      % ("edge", "ours", "faces", "far", "far2", "shar", "split", "gap", "len"))
rows = []
for key in sorted(users):
    if WANT and key not in WANT:
        continue
    who = sorted(set(users[key]))
    if len(who) != 2:
        continue
    curve = BRepAdaptor_Curve(TopoDS.Edge_s(edges.FindKey(key)))
    first, last = curve.FirstParameter(), curve.LastParameter()
    length = GCPnts_AbscissaPoint.Length_s(curve, first, last)
    hit = []
    for vi, p in enumerate(V):
        pr = GeomAPI_ProjectPointOnCurve(gp_Pnt(*p), curve.Curve().Curve(), first, last)
        if not pr.NbPoints() or pr.LowerDistance() > TOL:
            continue
        t = pr.LowerDistanceParameter()
        hit.append((float(GCPnts_AbscissaPoint.Length_s(curve, first, t)), vi))
    if len(hit) < 2:
        continue
    hit.sort()
    clusters = [[hit[0]]]
    for item in hit[1:]:
        if item[0] - clusters[-1][-1][0] <= CLUSTER:
            clusters[-1].append(item)
        else:
            clusters.append([item])
    a, b = who

    def has(c, f):
        return any(f in claim.get(vi, ()) for _, vi in c)

    pa = np.array([np.mean([s for s, _ in c]) for c in clusters if has(c, a) and not has(c, b)])
    pb = np.array([np.mean([s for s, _ in c]) for c in clusters if has(c, b) and not has(c, a)])
    both = sum(1 for c in clusters if has(c, a) and has(c, b))
    gap = 0.0
    if len(pa) and len(pb):
        gap = float(max(np.abs(pa[:, None] - pb[None, :]).min(1).max(),
                        np.abs(pb[:, None] - pa[None, :]).min(1).max()))
    print("%4d %5d %-9s %4d %4d %5d %5d %8.2f %8.1f"
          % (key, counts.get(key, 0), "%d%s/%d%s" % (a + 1, kinds[a][0], b + 1, kinds[b][0]),
             len(pa), len(pb), both, len(clusters) - both, gap, length))
    rows.append((key, a, b, len(clusters), both, len(clusters) - both, gap, length))
    if "-v" in sys.argv:
        for c in clusters:
            f = sorted({x + 1 for _, vi in c for x in claim.get(vi, ())})
            print("      %8.2f  faces %s" % (np.mean([s for s, _ in c]), f))

if rows:
    print("\n%d two-face edges" % len(rows))
    print("  clusters claimed by both sides: %d of %d (%.0f%%)"
          % (sum(r[4] for r in rows), sum(r[3] for r in rows),
             100.0 * sum(r[4] for r in rows) / max(1, sum(r[3] for r in rows))))
    gaps = np.array([r[6] for r in rows])
    print("  worst one-side gap: p50 %.2f / p90 %.2f / max %.2f mm"
          % (np.percentile(gaps, 50), np.percentile(gaps, 90), gaps.max()))
