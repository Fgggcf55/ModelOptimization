"""Is the trim ring a simple polygon?  Shoelace area, duplicate points, crossings."""
import sys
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
ring = np.asarray(C._surface_uv(surf, bounds, chains)[0], float)
a, b = ring, np.roll(ring, -1, axis=0)
shoelace = 0.5 * np.sum(a[:, 0] * b[:, 1] - b[:, 0] * a[:, 1])
print("ring %d pts, shoelace area %+.5f" % (len(ring), shoelace))
seg = np.linalg.norm(b - a, axis=1)
print("zero-length segments %d, min %.2e" % ((seg < 1e-12).sum(), seg.min()))

# proper crossings between non-adjacent segments
def cross(o, p, q):
    return (p[0] - o[0]) * (q[1] - o[1]) - (p[1] - o[1]) * (q[0] - o[0])

n = len(ring)
hits = 0
for i in range(n):
    p1, p2 = ring[i], ring[(i + 1) % n]
    for j in range(i + 1, n):
        if abs(i - j) <= 1 or (i == 0 and j == n - 1):
            continue
        q1, q2 = ring[j], ring[(j + 1) % n]
        d1, d2 = cross(p1, p2, q1), cross(p1, p2, q2)
        d3, d4 = cross(q1, q2, p1), cross(q1, q2, p2)
        if ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)):
            hits += 1
            if hits <= 5:
                print("  crossing %d-%d x %d-%d  %s %s %s %s" % (
                    i, i + 1, j, j + 1, np.round(p1, 3).tolist(), np.round(p2, 3).tolist(),
                    np.round(q1, 3).tolist(), np.round(q2, 3).tolist()))
print("crossings %d" % hits)
tri = C._delaunay(ring)
A = ring[tri[:, 0]]
B = ring[tri[:, 1]]
Cc = ring[tri[:, 2]]
signed = 0.5 * ((B[:, 0] - A[:, 0]) * (Cc[:, 1] - A[:, 1]) - (Cc[:, 0] - A[:, 0]) * (B[:, 1] - A[:, 1]))
print("delaunay %d tris, signed area %+.5f, negatives %d, zeros %d"
      % (len(tri), signed.sum(), (signed < 0).sum(), (signed == 0).sum()))
