import sys
sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / "9.xbf")
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})
for i in [12, 13, 17, 18, 11, 14]:
    surf, bounds, rev, loops, sides = faces[i]
    print("face %d rev %s bounds %s" % (i + 1, rev, np.round(bounds, 3)))
    for k, e in sides.items():
        print("   side %d cells %3d pole %-5s segs %s spans %s"
              % (k, e["cells"], e["pole"],
                 [(kk, len(counts) and int(counts.get(kk, -1))) for kk, _ in e["segs"]],
                 np.round(e["span"], 3)))
