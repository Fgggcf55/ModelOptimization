"""Step through the trim refinement on face 24."""
import sys, traceback
sys.path.insert(0, "tests"); sys.path.insert(0, "app"); sys.path.insert(0, "tests/_scratch")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
FI = int(sys.argv[2]) if len(sys.argv) > 2 else 24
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
rings = [np.asarray(r, float) for r in C._surface_uv(surf, bounds, chains)]
flat = np.vstack(rings)
rim = sum(float(np.linalg.norm(np.roll(ch, -1, axis=0) - ch, axis=1).sum()) for ch in chains)
chord = C._TRIM_FILL * rim / sum(len(ch) for ch in chains)
print("mean chord %.1f mm" % chord)
steps = C._domain_step(surf, rings, chord)
print("steps %s" % (np.round(steps, 5).tolist(),))
lattice = C._domain_lattice(rings, steps)
print("lattice %d points, uv bbox %s" % (len(lattice), np.round([lattice.min(0), lattice.max(0)], 3).tolist() if len(lattice) else "-"))
uv, tri = C._trim_domain(rings)
print("base: %d points %d triangles" % (len(uv), len(tri)))
try:
    pts, refined = C._refine_domain(uv, tri, lattice)
    print("refined: %d points %d triangles" % (len(pts), len(refined)))
except Exception as exc:
    print("FAILED:", exc)
    traceback.print_exc()
