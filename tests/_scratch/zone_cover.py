"""Is face 39's pancake overlapping?  Rasterise it and count layers."""
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
f = np.load(HERE / "_out" / "def5_zone.npz")
name = sys.argv[1] if len(sys.argv) > 1 else "39"
p, t = f["p" + name], f["t" + name]
c = p[t]
n = np.cross(c[:, 1] - c[:, 0], c[:, 2] - c[:, 0])
a = 0.5 * np.linalg.norm(n, axis=1)
unit = n / np.maximum(np.linalg.norm(n, axis=1), 1e-30)[:, None]
w = unit * a[:, None]
mean_n = w.sum(0) / max(np.linalg.norm(w.sum(0)), 0.0) if False else w.sum(0)
mean_n /= max(np.linalg.norm(mean_n), 1e-30)
print("mean normal %s" % np.array2string(mean_n, precision=3))
print("signed area %.2f  abs %.2f  tri %d" % (float((unit @ mean_n * a).sum()), a.sum(), len(t)))
# plane coordinates
basis = np.linalg.svd(p - p.mean(0), full_matrices=False)[2]
e1, e2 = basis[0], basis[1]
uv = np.stack([p @ e1, p @ e2], 1)
print("extent %s  sv %s" % (np.ptp(uv, 0), np.array2string(
    np.linalg.svd((p - p.mean(0)).T / np.sqrt(len(p)), compute_uv=False), precision=3)))
step = 0.05
lo = uv.min(0) - step
idx = ((uv - lo) / step).astype(int)
W, H = idx[:, 0].max() + 2, idx[:, 1].max() + 2
print("grid %d x %d, %.3f mm/px" % (W, H, step))
cover = np.zeros((W, H), dtype=np.int32)
# rasterise by barycentric sampling on a fine grid inside each triangle
for j in range(len(t)):
    tri = idx[t[j]].astype(float)
    if a[j] < 1e-9:
        continue
    lo2 = np.floor(tri.min(0)).astype(int) - 1
    hi2 = np.ceil(tri.max(0)).astype(int) + 1
    xs = np.arange(lo2[0], hi2[0] + 1)
    ys = np.arange(lo2[1], hi2[1] + 1)
    if len(xs) * len(ys) > 40000:
        continue
    X, Y = np.meshgrid(xs + 0.5, ys + 0.5, indexing="ij")
    P = np.stack([X.ravel(), Y.ravel()], 1)
    A, B, C = tri
    d = (B[1] - C[1]) * (A[0] - C[0]) + (C[0] - B[0]) * (A[1] - C[1])
    if abs(d) < 1e-12:
        continue
    l1 = ((B[1] - C[1]) * (P[:, 0] - C[0]) + (C[0] - B[0]) * (P[:, 1] - C[1])) / d
    l2 = ((C[1] - A[1]) * (P[:, 0] - C[0]) + (A[0] - C[0]) * (P[:, 1] - C[1])) / d
    l3 = 1 - l1 - l2
    inside = (l1 >= -0.02) & (l2 >= -0.02) & (l3 >= -0.02)
    if inside.any():
        Q = P[inside].astype(int)
        cover[Q[:, 0], Q[:, 1]] += 1
hit = cover > 0
print("covered px %d of %d; layers mean %.1f max %d" % (
    int(hit.sum()), W * H, float(cover[hit].mean()) if hit.any() else 0, int(cover.max())))
print("layer histogram:", {int(k): int(v) for k, v in
                          zip(*np.unique(cover[hit], return_counts=True))} if hit.any() else {})
# how many triangles are unique in plane coordinates?
key = np.round(uv[t], 3).reshape(len(t), -1)
print("unique triangles in plane %d of %d" % (len(np.unique(key, axis=0)), len(t)))
