"""Corrected spans: 72 and 156 do not run above the row, so they cut below only.

`line_span.py` reads the reference's own edges and shows 72 at v -4.00..46.85
only and 156 at -4.00..46.85 only; section 71.1 had them spanning both bands.
Two of the 5.29 corner moons are the shadow of that error: 72 was cutting the
upper band 0.04 mm from a circle, which is what pinched the corner off.

Sequence with the measured spans as bands:

    6 both   (25.75 35.25 100 126 184 226)      full
    row 46.85                                    full
    2 below  (72 156)                            down
    10 above (5.75 45.75 65.75 95.75 115.75 135.7 155.75 185.75 205.75)   up
    row 56.34, 10.5 (up of 56.34), 51.6          up
    row 11.5                                     down

    python tests/_scratch/span42.py           # this order
    python tests/_scratch/span42.py pinfirst  # 10.5 before the 56.34 row
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import diag42_area as A  # noqa: E402
import cross_row as CR  # noqa: E402
from forgebridge import paving  # noqa: E402

BOTH = (25.75, 35.25, 100.0, 126.0, 184.0, 226.0)
BELOW = (72.0, 156.0)
ABOVE = (5.75, 45.75, 65.75, 95.75, 115.75, 135.7, 155.75, 185.75, 205.75)
ROW = 46.85


def extent(region):
    outer = max(region, key=lambda r: abs(paving._area(r["pts"])))["pts"]
    return float(outer[:, 1].min()), float(outer[:, 1].max())


def apply_band(regions, position, axis, lo=None, hi=None):
    cut = 0
    for k in range(len(regions) - 1, -1, -1):
        region = regions[k]
        if len(region) <= 1:
            continue
        v0, v1 = extent(region)
        if lo is not None and v0 < lo - 1e-6:
            continue
        if hi is not None and v1 > hi + 1e-6:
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
    pinfirst = "pinfirst" in sys.argv
    region, cells, cols, rows_ = CR.reference(42)
    seq = [(u, "V", None, None) for u in BOTH] + [(ROW, "H", None, None)]
    seq += [(u, "V", None, ROW) for u in BELOW]
    if pinfirst:
        seq += [(10.5, "V", ROW, None)]
    seq += [(u, "V", ROW, None) for u in ABOVE]
    seq += [(56.34, "H", ROW, None)]
    if not pinfirst:
        seq += [(10.5, "V", 56.34, None)]
    seq += [(51.6, "H", ROW, None), (11.5, "H", None, ROW)]
    regions = [region]
    for position, axis, lo, hi in seq:
        n = apply_band(regions, position, axis, lo, hi)
        print("%s %7.2f %-4s cut %2d -> %2d" % (
            axis, position, "up" if lo is not None else ("down" if hi is not None else ""),
            n, len(regions)))
    ra = sorted(round(abs(paving._area(c)), 2) for c in cells)
    ga = A.areas(regions)
    print("\ncells %d / %d   area %.1f / %.1f   paired %d"
          % (len(ga), len(ra), sum(ga), sum(ra), A.pair(ga, ra)))
    print("ours " + " ".join("%.1f" % x for x in ga))


if __name__ == "__main__":
    main()
