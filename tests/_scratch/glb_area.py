import sys
sys.path.insert(0, "tests/_scratch")
import numpy as np
from pathlib import Path
from render11 import accessor, node_matrix, read_glb

for arg in sys.argv[1:]:
    js, blob = read_glb(Path(arg))
    P, T, base = [], [], 0
    for node in js.get("nodes", []):
        if "mesh" not in node:
            continue
        m = node_matrix(node)
        for prim in js["meshes"][node["mesh"]]["primitives"]:
            p = accessor(js, blob, prim["attributes"]["POSITION"]).astype(float)
            p = p @ m[:3, :3].T + m[:3, 3]
            t = accessor(js, blob, prim["indices"]).reshape(-1, 3).astype(np.int64) + base
            P.append(p); T.append(t); base += len(p)
    P = np.vstack(P); T = np.vstack(T)
    A = P[T]
    area = 0.5 * np.linalg.norm(np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]), axis=1).sum()
    print("%-28s tris %5d verts %5d area %8.4f" % (Path(arg).name, len(T), len(P), area))
