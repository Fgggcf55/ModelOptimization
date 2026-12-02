"""Three rows at the ratio the user sees: source / ours at 1% / MoI, with wireframe."""
import sys
import numpy as np
sys.path.insert(0, "tests/_scratch")
from render11 import triangles, setup, view, render, write_png, OUT
from fig3way import read_obj

W, H = 600, 620


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else "ratio_9_0.01.glb"
    ours = OUT / name
    ps, ts = triangles(OUT / "base9.glb")
    pv, tv = triangles(ours)
    pm, tm = read_obj("D:/moi_capture/_oracle/hull4_moi.obj")
    cam = setup(ps)
    q = view(ps, cam)
    X0 = (q[:, 0].min() + q[:, 0].max()) / 2
    Y0 = (q[:, 1].min() + q[:, 1].max()) / 2
    scale = min(W * 0.96 / max(np.ptp(q[:, 0]), 1e-9), H * 0.92 / max(np.ptp(q[:, 1]), 1e-9))
    box = (X0, Y0, scale)
    rows = [render(ps, ts, cam, box, W, H, wire=True),
            render(pv, tv, cam, box, W, H, wire=True),
            render(pm, tm, cam, box, W, H, wire=True)]
    gap = np.ones((10, W, 3), np.float32) * np.array([0.84, 0.86, 0.90], np.float32)
    img = rows[0]
    for r in rows[1:]:
        img = np.concatenate([img, gap, r], axis=0)
    out = OUT / ("q3_" + name.replace(".glb", ".png"))
    write_png(out, img)
    print("wrote", out, "ours tris", len(tv), "moi tris", len(tm))


if __name__ == "__main__":
    main()
