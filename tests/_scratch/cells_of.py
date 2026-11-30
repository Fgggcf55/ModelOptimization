"""Cell boxes of the plane at 289.84 in any MoI OBJ, in the file's own frame.

    python tests/_scratch/cells_of.py <ref.obj> [ref.obj ...]

Same reading as cut_model.reference_cells, minus the shift into product UV, so
two exports of the same part can be compared line for line.
"""
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")
from ring_match import plane_rings, simplify  # noqa: E402


def boxes(path):
    cells = [simplify(r) for r in plane_rings(path, 1.0, 289.84, 1)]
    out = []
    for q in cells:
        out.append((round(float(q[:, 0].min()), 2), round(float(q[:, 0].max()), 2),
                    round(float(q[:, 1].min()), 2), round(float(q[:, 1].max()), 2),
                    len(q)))
    return sorted(out)


def main():
    paths = sys.argv[1:]
    all_boxes = []
    for path in paths:
        b = boxes(path)
        all_boxes.append(b)
        print("%-46s %3d cells" % (path.split("/")[-1], len(b)))
    if len(all_boxes) == 2:
        a, c = set(all_boxes[0]), set(all_boxes[1])
        print("identical: %s   only-first %d   only-second %d"
              % (a == c, len(a - c), len(c - a)))
        for q in sorted(a - c):
            print("  - %s" % (q,))
        for q in sorted(c - a):
            print("  + %s" % (q,))


if __name__ == "__main__":
    main()
