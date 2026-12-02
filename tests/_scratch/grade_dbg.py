"""Where the graded iso and the graded CAD edge part company."""
import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app"); sys.path.insert(0, "tests/_scratch")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
IDENT = 9; FI = 23
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, _ = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})
samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}
surf, bounds, rev, loops, sides = faces[FI - 1]
print("cells", {k: sides[k]["cells"] for k in sorted(sides)})
print(_iso := None)
for k in sorted(sides):
    entry = sides[k]
    shared = C._side_points(entry, samples)
    curve, a0, a1 = C._iso(surf, bounds, 1 if k < 2 else 0, k % 2)
    moving = C._parameters(curve, len(shared) - 1, a0, a1)
    fixed = np.full_like(moving, bounds[k])
    pts, _ = C._surface_points(surf, fixed if k < 2 else moving, moving if k < 2 else fixed, rev)
    err = np.linalg.norm(np.asarray(pts) - shared, axis=1)
    print("side %d: segs %s, %d pts, worst %.4f mm at %d, median %.5f"
          % (k, [kk for kk, _ in entry["segs"]], len(shared), err.max(), int(np.argmax(err)), np.median(err)))
    if err.max() > 1e-3:
        # first few parameter gaps of each
        print("   edge spacing (mm):", np.round(np.linalg.norm(np.diff(shared, axis=0), axis=1), 1).tolist())
        print("   iso  spacing (mm):", np.round(np.linalg.norm(np.diff(np.asarray(pts), axis=0), axis=1), 1).tolist())
