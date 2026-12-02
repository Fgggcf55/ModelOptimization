"""Why does one grid face get n cells where MoI puts one?

For each grid face: parameter span, physical extent, the counts both axes ask for
at one angle, and the turn profile of the transverse line at n = 1, 2, 4.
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
MOI = {
    1: 9, 2: 9, 3: 10, 4: 13, 5: 13, 6: 10, 7: 13, 8: 13, 9: 13, 10: 13,
    11: 14, 12: 8, 13: 6, 14: 7, 15: 7, 16: 14, 17: 8, 18: 6, 19: 7,
    20: 1, 21: 18, 22: 17, 23: 15, 24: 77, 25: 77, 26: 13, 27: 15, 28: 13,
    29: 18, 30: 17, 31: 7,
}


def turn_profile(surf, bounds, axis, n, angle):
    curve, a, b = C._iso(surf, bounds, axis, 0.5)
    ts = C._parameters(curve, 2 * n, a, b)
    span = b - a
    ts = np.clip(ts, a + span * 1e-7, b - span * 1e-7)
    other = bounds[(1 - axis) * 2:(1 - axis) * 2 + 2]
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
    return per, seg, pts


def main():
    angle = float(sys.argv[1]) if len(sys.argv) > 1 else 12.0
    doc, label = cad_source.read_definition(STORE / "9.xbf")
    shape = XCAFDoc_ShapeTool.GetShape_s(label)
    faces, edges = C._faces(shape, tolerant=True)
    policy = (angle, 0.0, 35.0)
    counts, _ = C._grid_counts(faces, edges, policy, 240000, {})
    for i, (surf, bounds, rev, loops, sides) in enumerate(faces):
        if not sides or not sides[0].get("cells"):
            continue
        nu, nv = sides[2]["cells"], sides[0]["cells"]
        b = np.reshape(bounds, (2, 2))
        # physical extent of the patch
        us = np.linspace(b[0, 0], b[0, 1], 9)
        vs = np.linspace(b[1, 0], b[1, 1], 9)
        U, V = np.meshgrid(us, vs)
        p, _ = C._surface_points(surf, U.ravel(), V.ravel(), False)
        ext = p.max(0) - p.min(0)
        print("\nface %d  MoI %d   ours %dx%d = %d   uv span %.3f x %.3f  xyz %.2f x %.2f x %.2f"
              % (i + 1, MOI[i + 1], nu, nv, nu * nv,
                 b[0, 1] - b[0, 0], b[1, 1] - b[1, 0], *ext))
        for axis, n in ((0, nu), (1, nv)):
            per, seg, pts = turn_profile(surf, bounds, axis, n, angle)
            tot = np.linalg.norm(pts[-1] - pts[0])
            print("   axis %d n=%-2d  turn/cell %-28s  len/cell %-24s  total turn %.1f"
                  % (axis, n, np.round(per, 1).tolist()[:12],
                     np.round(seg, 0).tolist()[:12], float(per.sum())))
            for probe in (1, 2, 4):
                pp, ss, _ = turn_profile(surf, bounds, axis, probe, angle)
                print("      n=%-2d peak %6.1f  cells %s" % (probe, float(pp.max()),
                                                            np.round(pp, 0).tolist()))


if __name__ == "__main__":
    main()
