"""At each cut of the reference order, what else was on the table?

Replaying the reference's own fourteen lines is the only setting where the
recursion is known to end in the reference's eighteen cells, so this walks that
order and, just before each cut, dumps the candidate list of the region that the
cut is about to split -- with the region's own extent.  That is the context the
six conflicts were decided in, and it is where a tie-break has to be read from.

    python tests/_scratch/tie_audit.py
"""
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")
import arc_recursion as ar  # noqa: E402
from replay import REF_ORDER, line_of  # noqa: E402


def bbox(region):
    xs = np.concatenate([q["pts"][:, 0] for q in region])
    ys = np.concatenate([q["pts"][:, 1] for q in region])
    return float(xs.min()), float(xs.max()), float(ys.min()), float(ys.max())


def main():
    regions = [ar.load(288)]
    for n, (pos, axis) in enumerate(REF_ORDER, 1):
        if axis == "V":
            m, d = np.array([pos, 0.0]), np.array([0.0, 1.0])
        else:
            m, d = np.array([0.0, pos]), np.array([1.0, 0.0])
        # which region does this line actually split?
        target = None
        for k, region in enumerate(regions):
            if len(region) <= 1:
                continue
            left, right = ar.split_region(region, m, d)
            if left and right:
                target = (k, left, right, region)
                break
        if target is None:
            print("%2d %s %7.2f  !! does not split anything" % (n, axis, pos))
            continue
        k, left, right, region = target
        x0, x1, y0, y1 = bbox(region)
        rows = sorted(ar.candidates(region), key=lambda r: r[0])
        print("%2d cut %s %7.2f   region %6.2f..%6.2f x %5.2f..%5.2f  (%d rings)"
              % (n, axis, pos, x0, x1, y0, y1, len(region)))
        cheapest = rows[0][0] if rows else 1.0
        for cost, ri, i, j, e, span in rows:
            a, p, _d = line_of((cost, ri, i, j, e, span))
            mark = "  <-- this one" if abs(p - pos) < 0.06 else ""
            if cost <= max(cheapest, 1.0) * 1.6:
                print("      %s %7.2f  cost %6d  (+%4.0f%%)%s"
                      % (a, p, cost, 100.0 * (cost / max(cheapest, 1.0) - 1.0), mark))
        regions.pop(k)
        regions.extend([left, right])


if __name__ == "__main__":
    main()
