"""Where the paved mesh is open, in real millimetres."""
import sys
sys.path.insert(0, "tests/_scratch")
import numpy as np
from collections import Counter
from pathlib import Path
from render11 import triangles

path = Path(sys.argv[1])
P, T = triangles(path)
A, B, C = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]
area = np.linalg.norm(np.cross(B - A, C - A), axis=1) / 2
print("verts %d tris %d  bbox %s..%s" % (len(P), len(T), np.round(P.min(0), 4), np.round(P.max(0), 4)))
c = Counter()
for a, b, cc in T:
    for e in ((a, b), (b, cc), (cc, a)):
        c[tuple(sorted(e))] += 1
hist = Counter(c.values())
print("edge uses", dict(sorted(hist.items())))
open_e = np.array([e for e, n in c.items() if n == 1])
L = np.linalg.norm(P[open_e[:, 0]] - P[open_e[:, 1]], axis=1)
print("open edges %d  length mm: min %.3f  p50 %.3f  p90 %.3f  max %.3f  total %.1f"
      % (len(open_e), L.min(), np.percentile(L, 50), np.percentile(L, 90), L.max(), L.sum()))
big = L > 1.0
print("open edges longer than 1 mm: %d" % big.sum())
if big.any():
    mid = (P[open_e[big, 0]] + P[open_e[big, 1]]) / 2
    order = np.argsort(-L[big])[:12]
    for k in order:
        print("   len %8.1f at %s" % (L[big][k], np.round(mid[k], 1)))
