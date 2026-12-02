"""Every grid face, both axes: how the peak turn behaves as n doubles.

The doubling search only stops when a whole row fits under the angle; a crease
that stays in one cell never fits.  This prints the peak, the bad-cell count and
the total sweep so a stopping rule can be judged against MoI's own cell counts
(MoI paves every one of these faces as a 1 x n strip: 14, 8, 6, 7, 7 ...).
"""
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")
import numpy as np
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
# MoI paves each of these as a single row of n quads (V = 2(n+1)).
MOI = {11: 14, 12: 8, 13: 6, 14: 7, 15: 7, 16: 14, 17: 8, 18: 6, 19: 7,
       21: 18, 22: 17, 23: 15, 26: 13, 27: 15, 28: 13, 29: 18, 30: 17, 31: 7}


def profile(surf, bounds, axis, n):
    other = bounds[(1 - axis) * 2:(1 - axis) * 2 + 2]
    curve, a, b = C._iso(surf, bounds, axis, 0.5)
    ts = C._parameters(curve, 2 * n, a, b)
    span = b - a
    ts = np.clip(ts, a + span * 1e-7, b - span * 1e-7)
    across = 0.5 * (other[0] + other[1])
    fixed = np.full_like(ts, across)
    pts, norm, guessed, speed = C._surface_points(
        surf, ts if axis == 0 else fixed, fixed if axis == 0 else ts, False, report=True
    )
    step = np.rad2deg(C._turn(norm))
    if guessed.any():
        step = np.where(guessed[:-1] | guessed[1:], 0.0, step)
    per = step.reshape(n, 2).sum(1)
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1).reshape(n, 2).sum(1)
    return per, seg


def main():
    angle = float(sys.argv[1]) if len(sys.argv) > 1 else 12.0
    doc, label = cad_source.read_definition(STORE / "9.xbf")
    shape = XCAFDoc_ShapeTool.GetShape_s(label)
    faces, edges = C._faces(shape, tolerant=True)
    for i, (surf, bounds, rev, loops, sides) in enumerate(faces):
        if not sides:
            continue
        b = np.reshape(bounds, (2, 2))
        us, vs = np.linspace(b[0, 0], b[0, 1], 5), np.linspace(b[1, 0], b[1, 1], 5)
        U, V = np.meshgrid(us, vs)
        p, _ = C._surface_points(surf, U.ravel(), V.ravel(), False)
        segs = np.linalg.norm(np.diff(p.reshape(5, 5, 3), axis=0), axis=2)
        print("\nface %2d  MoI 1x%-2d  uv %.2fx%.2f  long %.0f  wide %.0f"
              % (i + 1, MOI.get(i + 1, 0), b[0, 1] - b[0, 0], b[1, 1] - b[1, 0],
                 segs.sum(1).max(), segs.sum(0).max()))
        for axis in (0, 1):
            row = []
            for n in (1, 2, 4, 8, 16, 32, 64):
                per, seg = profile(surf, bounds, axis, n)
                bad = int((per > angle + 1e-9).sum())
                row.append("%d:pk%3.0f/b%d/T%3.0f" % (n, per.max(), bad, per.sum()))
            print("   axis%d %s" % (axis, "  ".join(row)))


if __name__ == "__main__":
    main()
