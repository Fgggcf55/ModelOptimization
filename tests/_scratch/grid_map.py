"""Map the reference cells of one plane onto the fine grid they sit on.

Prints, for every reference cell, the fine grid cells it covers, so the union
pattern (running bond or not) can be read off directly.

    python tests/_scratch/grid_map.py <ref.obj> <axis> <level>
"""
import sys

import numpy as np

sys.path.insert(0, "tests/_scratch")
from ring_match import plane_rings, simplify  # noqa: E402


def area(q):
    x, y = q[:, 0], q[:, 1]
    return 0.5 * abs(float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y)))


def inside(point, ring):
    """Even-odd crossing test for a point against a closed ring."""
    x, y = point
    hit = False
    for i in range(len(ring)):
        x0, y0 = ring[i]
        x1, y1 = ring[(i + 1) % len(ring)]
        if (y0 > y) != (y1 > y):
            at = x0 + (y - y0) * (x1 - x0) / (y1 - y0)
            if at > x:
                hit = not hit
    return hit


def main():
    path, axis, level = sys.argv[1], int(sys.argv[2]), float(sys.argv[3])
    cells = [simplify(r) for r in plane_rings(path, 1.0, level, axis)]
    # reference frame -> our uv: u = x + 284.79 ; v = 134.37 - z  (04 only)
    for q in cells:
        q[:, 0] += 284.79
        q[:, 1] = 134.37 - q[:, 1]
    cells.sort(key=lambda q: (round(float(q[:, 1].min()), 1), float(q[:, 0].min())))
    us = sorted({round(float(q[:, 0].min()), 2) for q in cells}
                | {round(float(q[:, 0].max()), 2) for q in cells})
    vs = sorted({round(float(q[:, 1].min()), 2) for q in cells}
                | {round(float(q[:, 1].max()), 2) for q in cells})
    print("u lines", us)
    print("v lines", vs)
    print("%d reference cells, %d x %d grid" % (len(cells), len(us) - 1, len(vs) - 1))
    table = {}
    for j in range(len(vs) - 1):
        for i in range(len(us) - 1):
            centre = np.array([0.5 * (us[i] + us[i + 1]), 0.5 * (vs[j] + vs[j + 1])])
            for k, q in enumerate(cells):
                if inside(centre, q):
                    table[(j, i)] = k
                    break
    print("     " + "".join("%4d" % i for i in range(len(us) - 1)))
    for j in range(len(vs) - 1, 0, -1):
        row = "".join(
            ("%4s" % ("." if (j - 1, i) not in table else table[(j - 1, i)]))
            for i in range(len(us) - 1)
        )
        print("v%-3d %s" % (j - 1, row))
    print()
    for k, q in enumerate(cells):
        print("cell %2d  n=%2d  u %7.2f..%7.2f  v %6.2f..%6.2f  area %7.1f"
              % (k, len(q), q[:, 0].min(), q[:, 0].max(),
                 q[:, 1].min(), q[:, 1].max(), area(q)))


main()
