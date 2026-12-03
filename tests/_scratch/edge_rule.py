"""What chord height do our own boundary chords have, and what would a relative
tolerance ask for?

    ./runtime/python.exe tests/_scratch/edge_rule.py [def] [factor] [top]

`edge_sag.py` shows MoI's largest chord on a CAD edge sits at 1.0-1.9 x L/1000
over 74 edges spanning 184 mm to 9,572 mm -- a *relative* chord height, which is
the second argument `TessellateCurve` passes to `EquallySpacedPoints`
(`0x180541100`, §119.3).  We never implemented it: our boundary count comes from
the 12 deg rule alone, so on some edges we are far coarser than MoI and on others
far finer.

This probe reads each edge at our own count, measures the largest chord sag
against the curve, and inverts the law: how many chords would "sag <= factor *
L/1000" ask for.  Where that number is below ours, a relative cap is a way to
*remove* boundary nodes instead of adding them.
"""
import sys

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np
from pathlib import Path

from forgebridge import cad_cells as C, cad_source
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.GCPnts import GCPnts_AbscissaPoint
from OCP.GeomAbs import GeomAbs_Line
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.TopoDS import TopoDS

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
FACTOR = float(sys.argv[2]) if len(sys.argv) > 2 else 1.5
TOP = int(sys.argv[3]) if len(sys.argv) > 3 else 20
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")

doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})

KIND = {0: "line", 1: "circle", 2: "ellipse", 3: "hyperbola", 4: "parabola",
        5: "bezier", 6: "bspline", 7: "offset", 8: "other"}


def sag_of(curve, a, b, n, per=13):
    """Largest distance from the curve to its own n-chord polyline."""
    ts = np.linspace(a, b, n + 1)
    pts = np.array([list(curve.Value(float(t)).Coord()) for t in ts])
    worst = 0.0
    for i in range(n):
        lo, hi = ts[i], ts[i + 1]
        mid = np.array([list(curve.Value(float(t)).Coord())
                        for t in np.linspace(lo, hi, per + 2)[1:-1]])
        d = pts[i + 1] - pts[i]
        L2 = float(d @ d)
        if L2 < 1e-18:
            continue
        s = np.clip(((mid - pts[i]) @ d) / L2, 0.0, 1.0)
        worst = max(worst, float(np.linalg.norm(mid - (pts[i] + s[:, None] * d), axis=1).max()))
    return worst


rows = []
for k in range(1, edges.Size() + 1):
    edge = TopoDS.Edge_s(edges.FindKey(k))
    curve = BRepAdaptor_Curve(edge)
    if int(curve.GetType()) == GeomAbs_Line:
        continue
    a, b = curve.FirstParameter(), curve.LastParameter()
    length = float(GCPnts_AbscissaPoint.Length_s(curve, a, b))
    if length < 50.0:
        continue
    n = counts.get(k, 1)
    if n < 1:
        continue
    tol = FACTOR * length / 1000.0
    now = sag_of(curve, a, b, n)
    # smallest count that meets the relative tolerance, halving/doubling
    want, hi = None, 512
    lo = 1
    if sag_of(curve, a, b, 1) <= tol:
        want = 1
    else:
        while lo < hi:
            mid = (lo + hi) // 2
            if sag_of(curve, a, b, mid) <= tol:
                hi = mid
            else:
                lo = mid + 1
        want = lo
    rows.append(dict(k=k, kind=KIND.get(int(curve.GetType()), "?"), len=length,
                     n=n, sag=now, tol=tol, want=want))

print("%d curved edges;  factor %.2f x L/1000" % (len(rows), FACTOR))
over = [r for r in rows if r["want"] < r["n"]]
under = [r for r in rows if r["want"] > r["n"]]
print("over-sampled (relative cap would cut): %d edges, %d chords"
      % (len(over), sum(r["n"] - r["want"] for r in over)))
print("under-sampled (relative floor would add): %d edges, %d chords"
      % (len(under), sum(r["want"] - r["n"] for r in under)))
print("\nedge kind      len_mm   ours  sag_ours   tol   want  delta")
for r in sorted(rows, key=lambda r: r["want"] - r["n"])[:TOP]:
    print("%4d %-8s %8.1f %5d %9.3f %6.2f %5d %6d"
          % (r["k"], r["kind"], r["len"], r["n"], r["sag"], r["tol"], r["want"],
             r["want"] - r["n"]))
print("\n...the other end")
for r in sorted(rows, key=lambda r: r["want"] - r["n"])[-TOP:]:
    print("%4d %-8s %8.1f %5d %9.3f %6.2f %5d %6d"
          % (r["k"], r["kind"], r["len"], r["n"], r["sag"], r["tol"], r["want"],
             r["want"] - r["n"]))
