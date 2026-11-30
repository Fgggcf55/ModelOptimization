"""Side-by-side ring listing for one layer, matched by bounding box.

    ring_pair.py <aligned_ours.obj> <ref.obj> <axis> <level> [--full]

Aligned input: run ``ring_match_auto.py`` first, it leaves ``_aligned.obj`` next
to the export.  Rings are paired by overlapping box so the printed pairs are the
same cell in both models; the point lists show exactly where the two disagree.
"""

import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from ring_match import plane_rings, simplify  # noqa: E402


def box(q):
    return (float(q[:, 0].min()), float(q[:, 0].max()),
            float(q[:, 1].min()), float(q[:, 1].max()))


def area(q):
    x, y = q[:, 0], q[:, 1]
    return 0.5 * abs(float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y)))


def show(q, full):
    pts = q if full else q
    return " ".join("(%.2f,%.2f)" % (p[0], p[1]) for p in pts)


def main():
    ours, ref, axis, level = sys.argv[1], sys.argv[2], int(sys.argv[3]), float(sys.argv[4])
    full = "--full" in sys.argv
    mine = [simplify(r) for r in plane_rings(ours, 1.0, level, axis)]
    theirs = [simplify(r) for r in plane_rings(ref, 1.0, level, axis)]
    print("ours %d rings, ref %d rings" % (len(mine), len(theirs)))
    used = set()
    for a in sorted(mine, key=lambda q: -area(q)):
        ba = box(a)
        best, best_i = None, -1
        for i, b in enumerate(theirs):
            if i in used:
                continue
            bb = box(b)
            if bb[0] > ba[1] or bb[1] < ba[0] or bb[2] > ba[3] or bb[3] < ba[2]:
                continue
            ov = (min(ba[1], bb[1]) - max(ba[0], bb[0])) * (min(ba[3], bb[3]) - max(ba[2], bb[2]))
            if best is None or ov > best[0]:
                best, best_i = (ov, b), i
        if best is None:
            print("\nOURS n=%-3d area %9.2f box %s   (no ref overlap)"
                  % (len(a), area(a), np.round(ba, 2).tolist()))
            print("   " + show(a, full))
            continue
        used.add(best_i)
        b = best[1]
        print("\nours n=%-3d area %9.2f box %s" % (len(a), area(a), np.round(ba, 2).tolist()))
        print("   " + show(a, full))
        print("ref  n=%-3d area %9.2f box %s" % (len(b), area(b), np.round(box(b), 2).tolist()))
        print("   " + show(b, full))


main()
