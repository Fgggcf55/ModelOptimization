"""What does the deterministic tie-break cost us?

The reference picks the upper-row arc axis three times (u=110/222/278) and the
lower-row flat axis three times (u=144.5/164.5/194.5).  No cost rule can do
both, so a deterministic rule has to lose one side of every pair.  This builds
the cells for "always take the cheaper axis" (the lower-row flat, 2829 over the
upper-row arc, 4438) and compares the cell extents with the reference's 18.

    python tests/_scratch/alt_axes.py
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")
import numpy as np  # noqa: E402

from cut_model import HORIZONTALS, VERTICALS, build, reference_cells  # noqa: E402


def box(q):
    return (round(float(q[:, 0].min()), 1), round(float(q[:, 0].max()), 1),
            round(float(q[:, 1].min()), 1), round(float(q[:, 1].max()), 1))


def compare(tag, vertical, horizontal):
    graph, faces, holes = build(vertical, horizontal)
    ref = reference_cells()
    ours = {box(f) for f in faces}
    want = {box(q) for q in ref}
    print("%-28s cells %2d  extents %2d/%d match  extra %d  missing %d"
          % (tag, len(faces), len(ours & want), len(want),
             len(ours - want), len(want - ours)))
    for b in sorted(ours - want):
        print("      extra   u %7.1f..%7.1f v %5.1f..%5.1f" % b)
    for b in sorted(want - ours):
        print("      missing u %7.1f..%7.1f v %5.1f..%5.1f" % b)


def main():
    compare("reference's own set", VERTICALS, HORIZONTALS)
    swapped = [(104.5 if u == 110.0 else 214.5 if u == 222.0 else
                284.5 if u == 278.0 else u, v0, v1) for u, v0, v1 in VERTICALS]
    compare("cheaper axis (lower row)", swapped, HORIZONTALS)
    other = [(210.0 if False else u, v0, v1) for u, v0, v1 in VERTICALS]


if __name__ == "__main__":
    main()
