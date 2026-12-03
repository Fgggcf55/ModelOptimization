import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / "9.xbf")
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})
for fid in (11, 12, 13, 14, 15, 22, 23):
    surf, bounds, rev, loops, sides = faces[fid - 1]
    print("face %2d u %2d v %2d  segs %s  pole %s  ends %s" % (
        fid, sides[2]["cells"], sides[0]["cells"],
        {k: len(sides[k]["segs"]) for k in sorted(sides)},
        {k: bool(sides[k]["pole"]) for k in sorted(sides)},
        [(k, [round(float(t), 2) for t in sides[k]["spans"][0]]) if sides[k]["spans"] else None
         for k in sorted(sides)]))
