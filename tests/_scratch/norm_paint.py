"""Paint each triangle by its own normal, so facets and folds stand out.

    python tests/_scratch/norm_paint.py <glb-or-obj> <tag> [zoom]
"""
import sys
sys.path.insert(0, "tests/_scratch")
import numpy as np
from pathlib import Path
from render11 import OUT, project, raster, setup, triangles, view, write_png, outline

W, H = 620, 380


def read_obj(path):
    P, F = [], []
    for line in open(path, encoding="utf-8", errors="ignore"):
        if line.startswith("v "):
            P.append([float(x) for x in line.split()[1:4]])
        elif line.startswith("f "):
            F.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
    P = np.array(P) / 1000.0
    P = np.stack([P[:, 0], -P[:, 2], P[:, 1]], axis=1)
    T = []
    for f in F:
        for k in range(1, len(f) - 1):
            T.append((f[0], f[k], f[k + 1]))
    return P, np.array(T)


src = sys.argv[1]
tag = sys.argv[2] if len(sys.argv) > 2 else "norm"
zoom = float(sys.argv[3]) if len(sys.argv) > 3 else 1.9
if src.endswith(".obj"):
    P, T = read_obj(src)
else:
    P, T = triangles(OUT / src)

ps, _ = triangles(OUT / "base9.glb")
cam = setup(ps)
q = view(ps, cam)
x0 = q[:, 0].min()
off = float(sys.argv[4]) if len(sys.argv) > 4 else 0.055
box = (x0 + off * np.ptp(q[:, 0]), q[:, 1].mean(), zoom * 0.96 * W / np.ptp(q[:, 0]))

ss = 2
Wp, Hp = W * ss, H * ss
qq = view(P, cam)
x, y, z = project(qq, box[0], box[1], box[2] * ss, Wp, Hp)
n = np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]])
n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-15)
nv = n @ cam[2].T
cols = np.clip(nv * 0.5 + 0.5, 0, 1)
zbuf = np.full((Hp, Wp), -1e30, np.float32)
cbuf = np.empty((Hp, Wp, 3), np.float32)
cbuf[:] = np.array([0.98, 0.984, 0.99], np.float32)
raster(x, y, z, T, cols, Wp, Hp, zbuf, cbuf)
img = cbuf.reshape(H, ss, W, ss, 3).mean(axis=(1, 3))
m = outline(zbuf, 0.0035)
print("wrote", OUT / (tag + ".png"))
write_png(OUT / (tag + ".png"), img)
