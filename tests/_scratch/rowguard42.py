"""Why does the row 51.6 cut nothing in the nesting order?  Because of the guard.

The nesting order (56.34 row, 10.5, 51.6 row, 115.75/205.75) is what the spans
in `line_span.py` say the tree is.  In that order 51.6 cuts **0** pieces, and the
reason is not what §72.2 recorded ("115.75 got there first"): 115.75 has not run
yet.  The reason is that the row 46.85 runs *tangent* to the squares' bottom
edge (both at 46.85), so every piece above it comes out as a single ring with
the square spliced in as a notch -- and `_apply` skips a piece with one ring
("no opening left, it is finished"), even though the notch is still there and
the reference does cut it at 51.6 in two windows.

So this measures the guard, nothing else:

    nest          the nesting order, product guard            (34 cells)
    noguard       same order, rows ignore the one-ring guard
    noguard-v    same, and verticals ignore it too

    python tests/_scratch/rowguard42.py noguard
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import cross_row as CR  # noqa: E402
import diag42_area as A  # noqa: E402
import inter42 as I  # noqa: E402
from forgebridge import paving  # noqa: E402


def apply_row(regions, position, axis, band, guard):
    cut = 0
    for k in range(len(regions) - 1, -1, -1):
        region = regions[k]
        if guard and len(region) <= 1:
            continue
        if band is not None:
            v0, v1 = paving._extent(region)
            if band[0] is not None and v0 < band[0] - 1e-6:
                continue
            if band[1] is not None and v1 > band[1] + 1e-6:
                continue
        left, right = paving.split(region, position, axis)
        if not left or not right:
            continue
        regions.pop(k)
        regions.extend(paving.pieces(left))
        regions.extend(paving.pieces(right))
        cut += 1
    return cut


def main():
    mode = "nest"
    guard_v = True
    guard_h = True
    for a in sys.argv[1:]:
        if a in ("nest", "inter"):
            mode = a
        if a == "noguard":
            guard_h = False
        if a == "noguard-v":
            guard_h = False
            guard_v = False
    region, cells, cols, rows_ = CR.reference(42)
    regions = [region]
    for position, axis, lo, hi in I.sequence(mode):
        band = (lo, hi) if (lo is not None or hi is not None) else None
        guard = guard_h if axis == "H" else guard_v
        n = apply_row(regions, position, axis, band, guard)
        print("%s %7.2f  guard %d  cut %2d -> %2d" % (axis, position, guard, n, len(regions)))
    I.report(regions, cells)


if __name__ == "__main__":
    main()
