import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app")
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / "9.xbf")
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})
for i in (10, 11, 14, 21, 22):
    surf, bounds, rev, loops, sides = faces[i]
    print("row %d  axis0 -> %s  axis1 -> %s" % (i + 1,
          C._axis_count(surf, bounds, 0, (12.0, 0.0, 35.0), 480000, i),
          C._axis_count(surf, bounds, 1, (12.0, 0.0, 35.0), 480000, i)))
    for s, e in sides.items():
        print("   side %d cells %d segs %s" % (s, e["cells"], [(k, n) for k, n in e["segs"]]))
