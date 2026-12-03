import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
STORE = Path("tests/runs/hull4/out/USSNathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / "9.xbf")
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})
orig = C._uv_near
for fid, cell in ((11, (8, 1)), (13, (6, 1)), (23, (22, 3)), (26, (22, 3)), (22, (32, 1))):
    surf, bounds, rev, loops, sides = faces[fid - 1]
    row = []
    for n in (2, 3, 4, 6):
        C._uv_near = lambda s, p, u, v, steps=n, bounds=None: orig(s, p, u, v, steps=n, bounds=bounds)
        row.append(round(C._cell_measure(surf, bounds, rev, *cell)[0], 3))
    C._uv_near = orig
    print("face %2d %s  sag by steps 2/3/4/6 = %s" % (fid, cell, row))
