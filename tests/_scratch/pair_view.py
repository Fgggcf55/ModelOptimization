"""Side-by-side of one view: ours (top) against MoI (bottom), wireframe.

    ./runtime/python.exe tests/_scratch/pair_view.py now9.glb [plan|side|bow] [W]
"""
import sys

import numpy as np

sys.path.insert(0, "tests/_scratch")
from fig3way import read_obj
from render11 import OUT, render, setup, triangles, view, write_png


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else "now9.glb"
    which = sys.argv[2] if len(sys.argv) > 2 else "side"
    W = int(sys.argv[3]) if len(sys.argv) > 3 else 900
    H = int(W * 0.46)
    ps, ts = triangles(OUT / name)
    pm, tm = read_obj("D:/moi_capture/_oracle/hull4_moi.obj")
    cam = setup(ps)
    q = view(ps, cam)
    span_x, span_y = np.ptp(q[:, 0]), np.ptp(q[:, 1])
    if which == "bow":
        # The bow fills the left tenth of the plan view.
        box = (q[:, 0].min() + 0.055 * span_x, q[:, 1].mean(),
               1.9 * H * 0.94 / span_x)
    elif which == "side":
        # Look at the hull side: take the object's own long axis as x and drop
        # the third axis, which the camera already does.
        box = ((q[:, 0].min() + q[:, 0].max()) / 2,
               (q[:, 1].min() + q[:, 1].max()) / 2,
               min(W * 0.96 / span_x, H * 0.92 / span_y))
    else:
        box = ((q[:, 0].min() + q[:, 0].max()) / 2,
               (q[:, 1].min() + q[:, 1].max()) / 2,
               min(W * 0.96 / span_x, H * 0.92 / span_y))
    rows = [render(ps, ts, cam, box, W, H, wire=True),
            render(pm, tm, cam, box, W, H, wire=True)]
    gap = np.ones((8, W, 3), np.float32) * np.array([0.84, 0.86, 0.90], np.float32)
    out = OUT / ("pair_%s_%s.png" % (which, name.replace(".glb", "")))
    write_png(out, np.concatenate([rows[0], gap, rows[1]], axis=0))
    print("wrote", out, "ours", len(ts), "moi", len(tm),
          "ratio %.2f" % (len(ts) / max(len(tm), 1)))


if __name__ == "__main__":
    main()
