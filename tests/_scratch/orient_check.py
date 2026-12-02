"""Do a triangle's own plane and its corner normals agree in *sign*?

facet_where.py takes the absolute angle, which hides a face whose normals were
emitted inward -- that reads as a perfect facet.  Here the sign is kept, so a
flipped face shows up as a whole patch of negative dots.

    python tests/_scratch/orient_check.py <glb> [more.glb...]
"""
import sys
sys.path.insert(0, "tests/_scratch")
import numpy as np
from pathlib import Path
from render11 import accessor, node_matrix, read_glb


def main(path):
    js, blob = read_glb(Path(path))
    P, N, T = [], [], []
    base = 0
    for node in js.get("nodes", []):
        if "mesh" not in node:
            continue
        m = node_matrix(node)
        for prim in js["meshes"][node["mesh"]]["primitives"]:
            p = accessor(js, blob, prim["attributes"]["POSITION"]).astype(np.float64)
            p = p @ m[:3, :3].T + m[:3, 3]
            P.append(p)
            if "NORMAL" in prim["attributes"]:
                n = accessor(js, blob, prim["attributes"]["NORMAL"]).astype(np.float64)
                v = np.linalg.inv(m[:3, :3])
                n = n @ v.T
                n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-15)
                N.append(n)
            else:
                N.append(np.zeros_like(p))
            t = accessor(js, blob, prim["indices"]).reshape(-1, 3).astype(np.int64)
            T.append(t + base)
            base += len(p)
    P = np.vstack(P)
    N = np.vstack(N)
    T = np.vstack(T)
    A, B, C = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]
    cross = np.cross(B - A, C - A)
    area = np.linalg.norm(cross, axis=1) / 2
    ok = area > 1e-14
    fn = cross[ok] / (2 * area[ok])[:, None]
    cn = N[T[ok]].sum(1)
    cn /= np.maximum(np.linalg.norm(cn, axis=1, keepdims=True), 1e-15)
    dot = (fn * cn).sum(1)
    bad = dot < -0.2
    mid = (A[ok] + B[ok] + C[ok]) / 3
    print("%-18s tris %6d  normals flipped %5d (%.1f%%)  area %7.3f m2 of %.3f"
          % (Path(path).name, ok.sum(), bad.sum(), 100.0 * bad.sum() / ok.sum(),
             area[ok][bad].sum(), area[ok].sum()))
    if bad.any():
        m = mid[bad]
        print("    flipped bbox  x %+.2f..%+.2f  y %+.2f..%+.2f  z %+.2f..%+.2f"
              % (m[:, 0].min(), m[:, 0].max(), m[:, 1].min(), m[:, 1].max(),
                 m[:, 2].min(), m[:, 2].max()))
    weak = (dot < 0.2) & ~bad
    print("    dot < 0.2 but not flipped: %d tris, area %.3f m2"
          % (weak.sum(), area[ok][weak].sum()))


for arg in sys.argv[1:]:
    main(arg)
