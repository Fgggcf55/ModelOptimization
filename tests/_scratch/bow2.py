"""Zoom on the bow for an arbitrary pair of GLBs: ours on top, MoI below."""
import sys
sys.path.insert(0, "tests/_scratch")
import numpy as np
from render11 import OUT, render, setup, triangles, view, write_png
from pathlib import Path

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


ours = (sys.argv[1] if len(sys.argv) > 1 else "var9_ngons")
if not ours.endswith(".glb"):
    ours += ".glb"
tag = sys.argv[2] if len(sys.argv) > 2 else "bow2"
zoom = float(sys.argv[3]) if len(sys.argv) > 3 else 1.9
ps, ts = triangles(OUT / "base9.glb")
pv, tv = triangles(OUT / ours)
pm, tm = read_obj("D:/moi_capture/_oracle/hull4_moi.obj")
cam = setup(ps)
q = view(ps, cam)
x0 = q[:, 0].min()
box = (x0 + 0.055 * np.ptp(q[:, 0]), q[:, 1].mean(), zoom * 0.96 * W / np.ptp(q[:, 0]))
rows = [render(pv, tv, cam, box, W, H, wire=True),
        render(pm, tm, cam, box, W, H, wire=True)]
gap = np.ones((10, W, 3), np.float32) * np.array([0.84, 0.86, 0.90], np.float32)
write_png(OUT / (tag + ".png"), np.concatenate([rows[0], gap, rows[1]], axis=0))
