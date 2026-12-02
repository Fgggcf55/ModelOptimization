"""How a part's faces are routed: grid, trim or plane, and the cells each asks for.

    python tests/_scratch/route_count.py <def> <angle>
"""
import sys
sys.path.insert(0, "tests")
sys.path.insert(0, "app")
from pathlib import Path
import numpy as np

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
ident = int(sys.argv[1]) if len(sys.argv) > 1 else 11
angle = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0

doc, label = cad_source.read_definition(STORE / ("%d.xbf" % ident))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (angle, 0.0, 35.0), 480000, {})

kind = {}
for i, (surf, bounds, rev, loops, sides) in enumerate(faces):
    k = "grid" if sides else ("trim" if sides is None else "plane")
    kind.setdefault(k, []).append(i + 1)

print("faces %d  edges %d  estimate %d" % (len(faces), len(edges), est))
for k in ("grid", "trim", "plane"):
    print("%-6s %3d  %s" % (k, len(kind.get(k, [])), kind.get(k, [])[:40]))
if kind.get("grid"):
    tot = 0
    for i in kind["grid"]:
        sides = faces[i - 1][4]
        c = (sides[2]["cells"], sides[0]["cells"])
        tot += c[0] * c[1]
        print("   grid face %2d  %dx%d" % (i, c[0], c[1]))
    print("   grid cells %d" % tot)

vals = np.array(sorted(counts.values()), float)
print("counts n=%d sum=%d median=%.1f p90=%.1f max=%d"
      % (len(vals), int(vals.sum()), np.median(vals), np.percentile(vals, 90), vals.max()))
