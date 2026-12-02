import os, sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / "9.xbf")
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
surf, bounds, rev, loops, sides = faces[10]
axis, frac = 0, 0.5
other = bounds[(1 - axis) * 2:(1 - axis) * 2 + 2]
width = [float(np.median(C._transverse(surf, bounds, axis, f))) for f in (0.0, 0.5, 1.0)]
print("width", np.round(width, 2), "bounds", np.round(bounds, 3))
curve, a, b = C._iso(surf, bounds, axis, frac)
for n in (4, 8, 12, 14, 16):
    ts = np.clip(C._parameters(curve, 2 * n, a, b), a + (b - a) * 1e-7, b - (b - a) * 1e-7)
    fixed = np.full_like(ts, other[0] + frac * (other[1] - other[0]))
    pts, nm, guessed, speed = C._surface_points(surf, ts, fixed, False, report=True)
    step = np.rad2deg(C._turn(nm))
    turn = step.reshape(n, 2).sum(1)
    chord = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    w = speed[:, 1] * (other[1] - other[0])
    cell_w = np.maximum(np.maximum(w[:-1].reshape(n, 2), w[1:].reshape(n, 2)), 0)
    cell_w = cell_w.max(axis=1)
    print("n=%2d turn %s" % (n, np.round(turn, 1)))
    print("     cellw %s" % np.round(cell_w, 2))
    print("     chord %s" % np.round(np.linalg.norm(np.diff(pts,axis=0),axis=1).reshape(n,2).sum(1), 1))
