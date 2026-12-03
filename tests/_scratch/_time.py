import sys, time
sys.path.insert(0, "tests"); sys.path.insert(0, "app")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / "9.xbf")
shape = XCAFDoc_ShapeTool.GetShape_s(label)
t0 = time.perf_counter(); faces, edges = C._faces(shape, tolerant=True); t1 = time.perf_counter()
counts, est = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {}); t2 = time.perf_counter()
print("faces %.2fs  counts %.2fs  estimate %d" % (t1-t0, t2-t1, est))
