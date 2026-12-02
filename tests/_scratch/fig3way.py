"""Side-by-side: OCCT tessellation / our paving / MoI's own export for Hull4."""
import sys
import numpy as np
sys.path.insert(0, "tests/_scratch")
from render11 import triangles, setup, view, render, trim, write_png, OUT

W, H = 1180, 300


def read_obj(path):
    P, F = [], []
    for line in open(path, encoding="utf-8", errors="ignore"):
        if line.startswith("v "):
            P.append([float(x) for x in line.split()[1:4]])
        elif line.startswith("f "):
            F.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
    P = np.array(P) / 1000.0
    # MoI writes (x, y, z) with the hull running along y and up along -z.
    P = np.stack([P[:, 0], -P[:, 2], P[:, 1]], axis=1)
    T = []
    for f in F:
        for k in range(1, len(f) - 1):
            T.append((f[0], f[k], f[k + 1]))
    return P, np.array(T)


def main():
    ps, ts = triangles(OUT / "base9.glb")
    pv, tv = triangles(OUT / "var9_ngons.glb")
    pm, tm = read_obj("D:/moi_capture/_oracle/hull4_moi.obj")
    cam = setup(ps)
    q = view(ps, cam)
    X0 = (q[:, 0].min() + q[:, 0].max()) / 2
    Y0 = (q[:, 1].min() + q[:, 1].max()) / 2
    scale = min(W * 0.96 / max(np.ptp(q[:, 0]), 1e-9), H * 0.92 / max(np.ptp(q[:, 1]), 1e-9))
    box = (X0, Y0, scale)
    rows = [render(ps, ts, cam, box, W, H, wire=False),
            render(pv, tv, cam, box, W, H, wire=False),
            render(pm, tm, cam, box, W, H, wire=False)]
    gap = np.ones((10, W, 3), np.float32) * np.array([0.84, 0.86, 0.90], np.float32)
    img = rows[0]
    for r in rows[1:]:
        img = np.concatenate([img, gap, r], axis=0)
    write_png(OUT / "fig3way_hull4.png", img)


if __name__ == "__main__":
    main()
