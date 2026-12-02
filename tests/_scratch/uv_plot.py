"""ASCII plot of a trim face's uv ring, plus its interior lattice."""
import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app"); sys.path.insert(0, "tests/_scratch")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
FI = int(sys.argv[2]) if len(sys.argv) > 2 else 24
W, H = 68, 26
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
lo, hi = flat.min(0), flat.max(0)
canvas = [[" "] * W for _ in range(H)]

def put(p, ch):
    x = int(round((p[0] - lo[0]) / max(hi[0] - lo[0], 1e-12) * (W - 1)))
    y = int(round((p[1] - lo[1]) / max(hi[1] - lo[1], 1e-12) * (H - 1)))
    canvas[H - 1 - y][x] = ch

for ring in rings:
    a, b = ring, np.roll(ring, -1, axis=0)
    for p, q in zip(a, b):
        for t in np.linspace(0, 1, max(2, int(np.linalg.norm(q - p) * 200))):
            put(p + t * (q - p), "#")
for ring in rings:
    for p in ring:
        put(p, "o")
inside = C._inside_rings(flat, rings)
print("rings %d, bpts %d, shoelace %.4f" % (len(rings), len(flat), 0.5 * abs(np.sum(
    np.vstack(rings)[:, 0] * np.roll(np.vstack(rings), -1, axis=0)[:, 1]
    - np.roll(np.vstack(rings), -1, axis=0)[:, 0] * np.vstack(rings)[:, 1]))))
for row in canvas:
    print("|" + "".join(row) + "|")
