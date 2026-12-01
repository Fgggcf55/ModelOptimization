"""What the end points of face 42's row segments actually are.

Section 68 said the rows are a staircase; it read the steps off the outer boxes
of the reference cells, which is indirect.  This reads them off the cell
*outlines*: a cell whose v range starts or ends at a row has that row as an edge,
so its u range is one segment of that row.  Then every segment end is labelled --
a vertical, an opening's side, or the plate's own edge -- with the distance.

That answers the question a rule has to answer: are the ends verticals (so the
steps are "between the verticals") or opening sides (so the steps are "the walls
next to the openings")?

    python tests/_scratch/diag42_steps.py
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np  # noqa: E402

import arc_recursion as ar  # noqa: E402
import other_faces as O  # noqa: E402
from forgebridge import paving  # noqa: E402

LEVEL = {288: 0.0, 42: 2.5, 155: 15.0}


def load(index):
    region = ar.load(index)
    ux, vy = O.axes(index)
    cells = O.keep_largest(
        O.to_uv(O.ref_cells(LEVEL[index]), region,
                1.0 if ux > 0 else -1.0, 1.0 if vy < 0 else -1.0))
    lines = O.cut_lines(cells, region)
    cols = O.clusters([p for a, p, _ in lines if a == "V"])
    rows_ = O.clusters([p for a, p, _ in lines if a == "H"])
    return region, cells, cols, rows_


def segments(cells, row, tol=0.15):
    """The stretches of ``row`` that are really an edge of some cell.

    Not the cell's u range: a cell that goes round a pin has a bottom edge in
    two pieces, and its u range would join them.  So walk the edges and keep the
    ones whose both ends sit on the row.
    """
    out = []
    for q in cells:
        n = len(q)
        for i in range(n):
            a, b = q[i], q[(i + 1) % n]
            if abs(a[1] - row) > tol or abs(b[1] - row) > tol:
                continue
            lo, hi = sorted((round(float(a[0]), 2), round(float(b[0]), 2)))
            if hi - lo > 1e-6:
                out.append((lo, hi))
    out.sort()
    merged = []
    for a, b in out:
        if merged and abs(a - merged[-1][1]) < 0.01:
            merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))
    return out, merged


def label(value, cols, boxes, lo, hi, tol=0.2):
    for c in cols:
        if abs(c - value) <= tol:
            return "V%.2f" % c
    if abs(value - lo) <= tol:
        return "plate.lo"
    if abs(value - hi) <= tol:
        return "plate.hi"
    for o in boxes:
        for key in ("u0", "u1"):
            if abs(o[key] - value) <= tol:
                return "hole.%s" % key
    return "?"


def main():
    region, cells, cols, rows_ = load(42)
    boxes = paving.openings(region)
    outer = max(region, key=lambda r: abs(paving._area(r["pts"])))["pts"]
    lo, hi = float(outer[:, 0].min()), float(outer[:, 0].max())
    print("verticals " + " ".join("%.2f" % c for c in cols))
    for row in rows_:
        raw, merged = segments(cells, row)
        print("\nrow %.2f : %d cell edges, %d merged segments" % (row, len(raw), len(merged)))
        for a, b in merged:
            print("   %7.2f - %7.2f   %-9s -> %-9s"
                  % (a, b, label(a, cols, boxes, lo, hi), label(b, cols, boxes, lo, hi)))


if __name__ == "__main__":
    main()
