"""Open and non-manifold edge counts of an exported GLB."""
import sys
sys.path.insert(0, "tests/_scratch"); sys.path.insert(0, "tests"); sys.path.insert(0, "app")
import numpy as np
from collections import Counter
from mesh_io import read_glb_smooth

P, N, T = read_glb_smooth(sys.argv[1] if len(sys.argv) > 1 else "tests/_scratch/_out/check9.glb")
e = np.vstack([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]])
key = np.sort(e, axis=1)
count = Counter(map(tuple, key.tolist()))
open_edges = sum(1 for k, v in count.items() if v == 1)
nonmanifold = sum(1 for k, v in count.items() if v > 2)
A = P[T]
area = 0.5 * np.linalg.norm(np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]), axis=1)
print("%s: %d tris, %d verts, area %.3f m2 (units %.3f), open edges %d, non-manifold %d"
      % (sys.argv[1] if len(sys.argv) > 1 else "check9", len(T), len(P),
         area.sum() / 1e6, 1.0, open_edges, nonmanifold))
