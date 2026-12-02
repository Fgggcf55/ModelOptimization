"""Triangles whose own normal disagrees with their corner normals, located in space."""
import sys
sys.path.insert(0, "tests/_scratch")
import numpy as np
from collections import Counter
from pathlib import Path
from render11 import accessor, node_matrix, read_glb

path = Path(sys.argv[1])
js, blob = read_glb(path)
P, N, T = [], [], []
base = 0
for node in js.get("nodes", []):
    if "mesh" not in node:
        continue
    m = node_matrix(node)
    for prim in js["meshes"][node["mesh"]]["primitives"]:
        p = accessor(js, blob, prim["attributes"]["POSITION"]).astype(np.float64)
        p = p @ m[:3, :3].T + m[:3, 3]
        n = accessor(js, blob, prim["attributes"]["NORMAL"]).astype(np.float64)
        n = n @ np.linalg.inv(m[:3, :3])
        t = accessor(js, blob, prim["indices"]).reshape(-1, 3).astype(np.int64) + base
        P.append(p); N.append(n); T.append(t)
        base += len(p)
P = np.vstack(P); N = np.vstack(N); T = np.vstack(T)
key = np.round(P, 6)
_, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
P = P[first]; N = N[first][:0] if False else N[first]
T = inv.ravel()[T.reshape(-1)].reshape(-1, 3)
A, B, C = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]
fn = np.cross(B - A, C - A)
fn /= np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-15)
vn = N[T].sum(1)
vn /= np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-15)
ang = np.degrees(np.arccos(np.clip(np.abs((fn * vn).sum(1)), -1, 1)))
mid = (A + B + C) / 3
area = np.linalg.norm(np.cross(B - A, C - A), axis=1) / 2
print("tris %d  facet-vs-corner angle: p50 %.1f p90 %.1f p99 %.1f max %.1f"
      % (len(T), *np.percentile(ang, [50, 90, 99]), ang.max()))
for lo in (10, 20, 30, 45):
    m = ang > lo
    print("  >%2d deg: %4d tris  area %8.1f mm2  x %+.2f..%+.2f  y %+.2f..%+.2f  z %+.2f..%+.2f"
          % (lo, m.sum(), area[m].sum(),
             mid[m, 0].min(), mid[m, 0].max(), mid[m, 1].min(), mid[m, 1].max(),
             mid[m, 2].min(), mid[m, 2].max()))
# A long thin triangle alternating with its neighbour folds the shading: look for
# the worst offenders and say where they sit.
worst = np.argsort(-ang)[:15]
for k in worst:
    a = area[k]
    e = [np.linalg.norm(B[k] - A[k]), np.linalg.norm(C[k] - B[k]), np.linalg.norm(A[k] - C[k])]
    print("   %5.1f deg  area %7.2f  edges %s  at %s" % (ang[k], a,
          np.round(sorted(e), 2), np.round(mid[k], 2)))
