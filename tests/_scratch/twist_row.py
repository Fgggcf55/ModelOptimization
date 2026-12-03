"""Is a row bending or only twisting?

For one face and one axis, walk the three rows ``_axis_count`` reads and report,
at a few cell counts, both what the normal-turn gauge sees and what the geometry
actually does: the largest distance of a sample from the chord through the row's
two ends.  A straight row that twists has a big turn and a zero bend.

Usage: twist_row.py <def> <face> [face...]
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests")

from OCP.XCAFDoc import XCAFDoc_ShapeTool

from forgebridge import cad_cells as C, cad_source

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")


def bend_of(pts):
    """Largest perpendicular distance of the samples from their end chord."""
    a, b = pts[0], pts[-1]
    d = b - a
    length = float(np.linalg.norm(d))
    if length <= 0.0:
        return 0.0, 0.0
    rel = pts - a
    proj = rel @ d / length
    off = rel - np.outer(proj, d / length)
    return float(np.linalg.norm(off, axis=1).max()), length


def main():
    def_no = int(sys.argv[1])
    wanted = [int(a) for a in sys.argv[2:]]
    _doc, label = cad_source.read_definition(STORE / ("%d.xbf" % def_no))
    shape = XCAFDoc_ShapeTool.GetShape_s(label)
    faces, _edges = C._faces(shape, tolerant=True)

    for fi in wanted:
        surf, bounds, _rev, _loops, sides = faces[fi - 1]
        cells = [sides[k]["cells"] for k in range(4)] if sides else [0, 0, 0, 0]
        print("face %d  uv bounds %s  cells %s"
              % (fi, np.round(bounds, 3), cells))
        for axis in (0, 1):
            for fraction in (0.0, 0.5, 1.0):
                curve, a, b = C._iso(surf, bounds, axis, fraction)
                other = bounds[(1 - axis) * 2: (1 - axis) * 2 + 2]
                across = other[0] + fraction * (other[1] - other[0])
                print("  axis %d frac %.1f" % (axis, fraction))
                for n in (1, 2, 4, 8, 16):
                    ts = C._parameters(curve, 2 * n, a, b)
                    fixed = np.full_like(ts, across)
                    pts, norm, guessed, _speed = C._surface_points(
                        surf, ts if axis == 0 else fixed,
                        fixed if axis == 0 else ts, False, report=True)
                    step = np.rad2deg(C._turn(norm))
                    bend_step = np.rad2deg(C._bending_turn(norm, pts))
                    turn = step.reshape(n, 2).sum(1)
                    bturn = bend_step.reshape(n, 2).sum(1)
                    bend, chord = bend_of(pts)
                    arc = float(np.linalg.norm(np.diff(pts, axis=0), axis=1).sum())
                    print("    n=%-3d turn %6.2f/%6.2f  bendturn %6.2f/%6.2f | chord %8.1f  "
                          "arc/chord %.6f | bend %6.2f"
                          % (n, turn.max(), turn.mean(), bturn.max(), bturn.mean(),
                             chord, arc / max(chord, 1e-12), bend))
        print()


if __name__ == "__main__":
    main()
