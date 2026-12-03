"""How many k-d leaves would the export's own size cap produce?

    python tests/_scratch/leaf_cap.py [def] [angle] [cap_mm]

``IwSurfaceTessDriver::TestAgainstTolerances`` reads three absolute tolerances
(§123): ``+0x30`` size / ``+0x38`` min side / ``+0x48`` aspect.  The driver the
exporter builds sets them to ``MaxEdgeLength`` / 0 / 0, so the only active
absolute test is "both 3D sides of the leaf <= MaxEdgeLength".

This probe answers a single question: if that cap is real, how many leaves does
each face need?  It measures the domain's two 3D spans on the same three rows the
grid samples, then prints

    face  cells  u mm  v mm  leaves(ceil)  leaves(halve)

``leaves(ceil)`` divides each span by the cap (a lower bound: any split rule
needs at least that many).  ``leaves(halve)`` assumes the tree halves the
parameter range per split, which is what a k-d tree does, and is therefore the
number MoI would actually reach.
"""
import math
import sys

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
from pathlib import Path

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
CAP = float(sys.argv[3]) if len(sys.argv) > 3 else 125.0

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, {})


def span(surf, bounds, axis):
    """Worst 3D length across the domain in one parameter direction."""
    worst = 0.0
    for f in (0.0, 0.5, 1.0):
        curve, a, b = C._iso(surf, bounds, axis, f)
        length = C.GCPnts_AbscissaPoint.Length_s(curve, a, b)
        if math.isfinite(length):
            worst = max(worst, length)
    return worst


def halve_leaves(u, v):
    ku = 0 if u <= CAP else int(math.ceil(math.log2(u / CAP)))
    kv = 0 if v <= CAP else int(math.ceil(math.log2(v / CAP)))
    return (1 << ku) * (1 << kv)


print("face  cells    u mm    v mm  leaves(ceil)  leaves(halve)")
total_ceil = total_halve = 0
rows = []
for ti, (surf, bounds, _, _, sides) in enumerate(faces):
    if not sides:
        continue
    n = max(
        max(int(sides[(2, 3)[a]]["cells"]), int(sides[(0, 1)[a]]["cells"]))
        for a in (0, 1)
    )
    u = span(surf, bounds, 0)
    v = span(surf, bounds, 1)
    if not (u > 0 and v > 0):
        continue
    ceil_leaves = int(math.ceil(u / CAP) * math.ceil(v / CAP))
    h = halve_leaves(u, v)
    total_ceil += ceil_leaves
    total_halve += h
    rows.append((h, ti + 1, n, u, v, ceil_leaves, h))
    print("%4d  %5d  %7.0f  %6.0f  %12d  %12d" % (ti + 1, n, u, v, ceil_leaves, h))

print()
print("grid faces: %d   now %d cells" % (len(rows), sum(r[2] for r in rows)))
print("at cap %.0f mm: >= %d leaves (ceil), %d (halving)" % (CAP, total_ceil, total_halve))
print("triangles if ported: >= %d (vs 1,778 now, gate 1 = 1,912)" % (total_ceil * 2))
print()
print("largest caps:")
for h, face, n, u, v, cl, _ in sorted(rows, reverse=True)[:6]:
    print(
        "  face %2d  now %3d cells  u %6.0f  v %5.0f  -> %6d leaves (%4.0fx cells)"
        % (face, n, u, v, h, h / max(n * n, 1))
    )
