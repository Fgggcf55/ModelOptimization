"""Replay _axis_count's masking for one face, axis and fraction."""
import sys
sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np
from pathlib import Path

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
face_no, axis, frac = int(sys.argv[1]), int(sys.argv[2]), float(sys.argv[3])
doc, label = cad_source.read_definition(STORE / "9.xbf")
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
surf, bounds, reverse, loops, sides = faces[face_no - 1]
width = [float(np.median(C._transverse(surf, bounds, axis, f))) for f in (0.0, 0.5, 1.0)]
floor = 1e-3 * max(width)
narrow = width[int(frac * 2)]
print("bounds %s widths %s floor %.4f narrow %.4f" % (np.round(bounds, 3),
      np.round(width, 1), floor, narrow))
other = bounds[(1 - axis) * 2:(1 - axis) * 2 + 2]
curve, a, b = C._iso(surf, bounds, axis, frac)
for n in (1, 2, 4, 6, 8):
    ts = C._parameters(curve, 2 * n, a, b)
    span = b - a
    ts = np.clip(ts, a + span * 1e-7, b - span * 1e-7)
    across = other[0] + frac * (other[1] - other[0])
    if frac in (0.0, 1.0) and other[1] != other[0]:
        across += (other[1] - other[0]) * 1e-7 * (1 if frac == 0.0 else -1)
    fixed = np.full_like(ts, across)
    pts, norm, guessed, speed = C._surface_points(
        surf, ts if axis == 0 else fixed, fixed if axis == 0 else ts, False, report=True)
    step = np.rad2deg(C._turn(norm))
    thin = speed[:, 1 - axis] * (other[1] - other[0]) < floor
    drop = np.ones(len(step) + 1, bool) if narrow <= floor else (guessed | thin)
    fallback = False
    if (drop[:-1] | drop[1:]).all():
        drop = guessed.copy()
        fallback = True
    dead = drop[:-1] | drop[1:]
    turn = np.where(dead, 0.0, step).reshape(n, 2).sum(1)
    print("  n=%d raw %s\n        drop %s fallback %s alive %d mean %.1f peak %.1f"
          % (n, np.round(step, 1), drop.astype(int), fallback, int((~dead).sum()),
             turn.mean(), turn.max()))
