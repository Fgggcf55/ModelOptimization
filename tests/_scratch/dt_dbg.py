"""Check the hand Delaunay on face 24's uv ring: Euler, area, lost edges."""
import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app"); sys.path.insert(0, "tests/_scratch")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

IDENT = 9
FI = 24
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})
samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}
surf, bounds, rev, loops, sides = faces[FI - 1]
chains = []
for loop in loops:
    pieces = [samples[k][::-1] if r else samples[k] for k, r in loop]
    chains.append(np.vstack([q if not j else q[1:] for j, q in enumerate(pieces)]))
ring = np.asarray(C._surface_uv(surf, bounds, chains)[0], float)
print("ring %d pts, uv bbox %s" % (len(ring), np.round([ring.min(0), ring.max(0)], 4).tolist()))

# how many points lie on each bounding line
lo, hi = ring.min(0), ring.max(0)
for side, mask in (("u=lo", np.abs(ring[:, 0] - lo[0]) < 1e-9),
                   ("u=hi", np.abs(ring[:, 0] - hi[0]) < 1e-9),
                   ("v=lo", np.abs(ring[:, 1] - lo[1]) < 1e-9),
                   ("v=hi", np.abs(ring[:, 1] - hi[1]) < 1e-9)):
    print("  %s: %d pts" % (side, mask.sum()))

for label, pts in (("boundary only", ring),):
    tri = C._delaunay(pts)
    edgeset = set(map(tuple, np.sort(np.vstack([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]]), axis=1).tolist()))
    missing = []
    for i in range(len(pts)):
        j = (i + 1) % len(pts)
        key = (min(i, j), max(i, j))
        if key not in edgeset:
            missing.append((i, j))
    print("%s: %d tris (euler %d), %d missing ring edges"
          % (label, len(tri), len(pts) - 2, len(missing)))
    for i, j in missing[:8]:
        print("   missing %d-%d  %s -> %s  len %.4f" % (i, j, np.round(pts[i], 4).tolist(),
                                                        np.round(pts[j], 4).tolist(),
                                                        np.linalg.norm(pts[i] - pts[j])))
