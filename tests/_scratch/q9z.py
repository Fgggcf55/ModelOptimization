"""Close-up of one region, three rows: source / ours / MoI, wired."""
import sys
import numpy as np
sys.path.insert(0, "tests/_scratch")
from render11 import triangles, setup, view, render, project, write_png, OUT
from fig3way import read_obj

W, H = 620, 460


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else "ratio_9_0.01.glb"
    cx = float(sys.argv[2]) if len(sys.argv) > 2 else 0.5
    cy = float(sys.argv[3]) if len(sys.argv) > 3 else 0.5
    zoom = float(sys.argv[4]) if len(sys.argv) > 4 else 4.0
    tag = sys.argv[5] if len(sys.argv) > 5 else "z1"
    ps, ts = triangles(OUT / "base9.glb")
    pv, tv = triangles(OUT / name)
    pm, tm = read_obj("D:/moi_capture/_oracle/hull4_moi.obj")
    cam = setup(ps)
    q = view(ps, cam)
    X0 = q[:, 0].min() + cx * np.ptp(q[:, 0])
    Y0 = q[:, 1].min() + cy * np.ptp(q[:, 1])
    base = min(0.96 * W / np.ptp(q[:, 0]), 0.92 * H / np.ptp(q[:, 1]))
    box = (X0, Y0, base * zoom)
    rows = [render(ps, ts, cam, box, W, H),
            render(pv, tv, cam, box, W, H, wire=True),
            render(pm, tm, cam, box, W, H, wire=True)]
    gap = np.ones((8, W, 3), np.float32) * np.array([0.84, 0.86, 0.90], np.float32)
    img = rows[0]
    for r in rows[1:]:
        img = np.concatenate([img, gap, r], axis=0)
    out = OUT / f"qzoom_{tag}.png"
    write_png(out, img)
    print("wrote", out, "ours", len(tv), "moi", len(tm))


if __name__ == "__main__":
    main()
