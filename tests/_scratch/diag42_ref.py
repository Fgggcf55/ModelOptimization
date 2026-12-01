"""Face 42's reference cells, laid out: box, area, vertex count, hole count.

30 cells on a 261.5 x 67.6 plate.  The counts alone say nothing (63 ours vs 30
reference), so print where the reference cells actually are: which u ranges they
span, how tall they are, and whether they wrap a notch.  That is the shape the
material walk has to reproduce.

    python tests/_scratch/diag42_ref.py
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np  # noqa: E402

import arc_recursion as ar  # noqa: E402
import other_faces as O  # noqa: E402
from forgebridge import paving  # noqa: E402

LEVEL = {288: 0.0, 42: 2.5, 155: 15.0}


def main():
    index = int(sys.argv[1]) if len(sys.argv) > 1 else 42
    region = ar.load(index)
    ux, vy = O.axes(index)
    cells = O.keep_largest(
        O.to_uv(O.ref_cells(LEVEL[index]), region,
                1.0 if ux > 0 else -1.0, 1.0 if vy < 0 else -1.0))
    print("face %d  reference cells %d" % (index, len(cells)))
    rows = []
    for c in cells:
        pts = np.asarray(c, float)
        rows.append((round(float(pts[:, 0].min()), 2), round(float(pts[:, 0].max()), 2),
                     round(float(pts[:, 1].min()), 2), round(float(pts[:, 1].max()), 2),
                     round(abs(paving._area(pts)), 2), len(pts)))
    for r in sorted(rows):
        print("  u %7.2f-%7.2f  v %6.2f-%6.2f  area %8.2f  pts %3d" % r)
    tot = sum(r[4] for r in rows)
    print("  area sum %.1f   min %.1f   max %.1f" % (tot, min(r[4] for r in rows),
                                                     max(r[4] for r in rows)))


if __name__ == "__main__":
    main()
