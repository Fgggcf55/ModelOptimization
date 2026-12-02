"""Shaded only, ours above MoI, at the bow."""
import sys
sys.path.insert(0, "tests/_scratch")
import numpy as np
from render11 import OUT, render, setup, triangles, view, write_png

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


ps, ts = triangles(OUT / "base9.glb")
pv, tv = triangles(OUT / "var9_ngons.glb")
pm, tm = read_obj("D:/moi_capture/_oracle/hull4_moi.obj")
cam = setup(ps)
q = view(ps, cam)
x0 = q[:, 0].min()
box = (x0 + 0.055 * np.ptp(q[:, 0]), q[:, 1].mean(), 1.9 * 0.96 * W / np.ptp(q[:, 0]))
rows = [render(ps, ts, cam, box, W, H), render(pv, tv, cam, box, W, H),
        render(pm, tm, cam, box, W, H)]
gap = np.ones((10, W, 3), np.float32) * np.array([0.84, 0.86, 0.90], np.float32)
write_png(OUT / "shade_bow.png", np.concatenate([rows[0], gap, rows[1], gap, rows[2]], axis=0))
