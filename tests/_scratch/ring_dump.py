"""List the plane cells of both models side by side, to see what differs."""
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from ring_match import plane_rings, simplify  # noqa: E402


def box(ring):
    q = np.asarray(ring, dtype=float)
    return (round(float(q[:, 0].min()), 2), round(float(q[:, 0].max()), 2),
            round(float(q[:, 1].min()), 2), round(float(q[:, 1].max()), 2))


def main():
    ours, ref, scale, level = sys.argv[1], sys.argv[2], float(sys.argv[3]), float(sys.argv[4])
    mine = [simplify(r) for r in plane_rings(ours, scale, level)]
    theirs = [simplify(r) for r in plane_rings(ref, 1.0, level)]
    print('ours %d ref %d' % (len(mine), len(theirs)))
    print('--- ours ---')
    for r in sorted(mine, key=lambda r: (box(r)[2], box(r)[0])):
        print('  n=%-3d %s' % (len(r), box(r)))
    print('--- ref ---')
    for r in sorted(theirs, key=lambda r: (box(r)[2], box(r)[0])):
        print('  n=%-3d %s' % (len(r), box(r)))


main()
