"""Readers shared by the figure scripts.

``shade_smooth.py`` opens with its own camera and writes a PNG the moment it is
imported, so a script that only wants its OBJ/GLB readers ends up rendering
twice.  These two live here instead.
"""
import sys
sys.path.insert(0, "tests/_scratch")
import numpy as np
from pathlib import Path

from render11 import accessor, node_matrix, read_glb


def read_glb_smooth(path):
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
            n = accessor(js, blob, prim["attributes"]["NORMAL"]).astype(np.float64)
            n = n @ np.linalg.inv(m[:3, :3]).T
            n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-15)
            t = accessor(js, blob, prim["indices"]).reshape(-1, 3).astype(np.int64) + base
            P.append(p)
            N.append(n)
            T.append(t)
            base += len(p)
    return np.vstack(P), np.vstack(N), np.vstack(T)


def read_obj_smooth(path):
    P, N, F = [], [], []
    for line in open(path, encoding="utf-8", errors="ignore"):
        if line.startswith("v "):
            P.append([float(x) for x in line.split()[1:4]])
        elif line.startswith("vn "):
            N.append([float(x) for x in line.split()[1:4]])
        elif line.startswith("f "):
            F.append([tuple(t.split("/")) for t in line.split()[1:]])
    P = np.array(P) / 1000.0
    N = np.array(N)
    swap = lambda a: np.stack([a[:, 0], -a[:, 2], a[:, 1]], axis=1)
    P = swap(P)
    N = swap(N)
    N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-15)
    T = []
    for f in F:
        idx = [int(t[0]) - 1 for t in f]
        for k in range(1, len(idx) - 1):
            T.append((idx[0], idx[k], idx[k + 1]))
    return P, N, np.array(T)
