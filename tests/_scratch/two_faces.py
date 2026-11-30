"""Every plane of a MoI export, cell by cell: are the two faces of a plate paved
the same way?

The replica plate is a solid, so MoI exports cells on *both* of its large faces.
`oracle_mirror.cells()` picks one plane by area, and the two faces have equal
area, so which one it reads was never controlled.  Face 288 of p04 is REVERSED
with a +Z surface normal -- i.e. it is the bottom face of the material -- so if
the two faces pave differently, every replica comparison so far mixed two
answers, and the reference may well be the one we were not reading.

    python tests/_scratch/two_faces.py <obj> [<obj> ...]
"""
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

from ring_match import plane_rings, simplify  # noqa: E402
from wire_diff import read  # noqa: E402


def planes(path, top=6):
    verts, _ = read(path)
    out = []
    for ax in (0, 1, 2):
        vals, cnt = np.unique(np.round(verts[:, ax], 2), return_counts=True)
        # a plane that carries a large face has many vertices on exactly one value
        for i in np.argsort(-cnt)[:top]:
            lv = float(vals[i])
            rings = [simplify(r) for r in plane_rings(path, 1.0, lv, ax)]
            if not rings:
                continue
            area = 0.0
            for q in rings:
                x, y = q[:, 0], q[:, 1]
                area += 0.5 * abs(float(np.dot(x, np.roll(y, -1))
                                        - np.dot(np.roll(x, -1), y)))
            out.append((ax, lv, len(rings), area, rings))
    return out


def bars(rings):
    us = sorted({round(float(q[:, 0].min()), 1) for q in rings}
                | {round(float(q[:, 0].max()), 1) for q in rings})
    vs = sorted({round(float(q[:, 1].min()), 1) for q in rings}
                | {round(float(q[:, 1].max()), 1) for q in rings})
    return us, vs


def report(path):
    print("=" * 76)
    print(path)
    got = planes(path)
    got.sort(key=lambda t: -t[3])
    for ax, lv, n, area, rings in got[:6]:
        us, vs = bars(rings)
        print("  axis %d  level %9.2f  %3d rings  area %10.1f" % (ax, lv, n, area))
        print("      u %s" % us)
        print("      v %s" % vs)


if __name__ == "__main__":
    for p in sys.argv[1:]:
        report(p)
