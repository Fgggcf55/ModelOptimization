"""Reference plane cells of one layer, as boxes, for eyeballing a partition.

    ref_cells.py <ref.obj> <axis> <level>
"""

import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from ring_match import plane_rings, simplify  # noqa: E402


def area(q):
    x, y = q[:, 0], q[:, 1]
    return 0.5 * abs(float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y)))


def main():
    path, axis, level = sys.argv[1], int(sys.argv[2]), float(sys.argv[3])
    rings = [simplify(r) for r in plane_rings(path, 1.0, level, axis)]
    rings.sort(key=lambda q: (-round(float(q[:, 1].min()), 1), float(q[:, 0].min())))
    print("%d cells" % len(rings))
    for q in rings:
        print("  n=%-3d u %8.2f..%8.2f  v %8.2f..%8.2f  area %8.1f"
              % (len(q), q[:, 0].min(), q[:, 0].max(), q[:, 1].min(), q[:, 1].max(), area(q)))


main()
