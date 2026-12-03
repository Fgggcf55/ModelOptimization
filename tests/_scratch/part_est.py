"""Estimate and per-face grid counts of a whole cached definition, coarsen on/off."""
import os, sys, time
sys.path.insert(0, "tests"); sys.path.insert(0, "app")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
ident = sys.argv[1] if len(sys.argv) > 1 else "6"
flag = sys.argv[2] if len(sys.argv) > 2 else ""
if flag:
    os.environ[flag] = "1"
doc, label = cad_source.read_definition(STORE / ("%s.xbf" % ident))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
t0 = time.perf_counter()
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 10 ** 9, {})
t1 = time.perf_counter()
kinds = {}
for i, (_, _, _, loops, sides) in enumerate(faces):
    k = "trim" if sides is None else ("grid" if sides else "plane")
    kinds[k] = kinds.get(k, 0) + 1
print("def %s %s faces %d %s estimate %d in %.1fs"
      % (ident, flag or "(coarsen)", len(faces), kinds, est, t1 - t0))
