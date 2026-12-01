"""Section 72.5: a row goes before the verticals whose span starts at that row.

`span42.py` runs the row 51.6 after 115.75 / 205.75, so by the time 51.6 is
applied the pieces it should split (100-126 and 184-226) have already been cut
by those two verticals and the row finds 0 pieces.  The measured spans say those
two verticals start *at* 51.6, i.e. they live only above the row.  So the order
should interleave: row 51.6, then 115.75 / 205.75, then row 56.34, then 10.5.

That is the only difference from `span42.py`.  Everything else (the 6 / 2 / 10
split of the verticals, the bands) is §72's.

    python tests/_scratch/inter42.py            # interleaved
    python tests/_scratch/inter42.py base       # span42's order, for comparison
    python tests/_scratch/inter42.py 115 205    # pin those before the 51.6 row
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import cross_row as CR  # noqa: E402
import diag42_area as A  # noqa: E402
from forgebridge import paving  # noqa: E402

BOTH = (25.75, 35.25, 100.0, 126.0, 184.0, 226.0)
BELOW = (72.0, 156.0)
ABOVE = (5.75, 45.75, 65.75, 95.75, 135.7, 155.75, 185.75)
PIN = (115.75, 205.75)
ROW = 46.85
ROW2 = 51.6
ROW3 = 56.34


def sequence(mode):
    seq = [(u, "V", None, None) for u in BOTH]
    seq += [(ROW, "H", None, None)]
    seq += [(u, "V", None, ROW) for u in BELOW]
    seq += [(u, "V", ROW, None) for u in ABOVE]
    if mode == "pin":                       # span42: pin first, then both rows
        seq += [(u, "V", ROW2, None) for u in PIN]
        seq += [(ROW3, "H", ROW, None)]
        seq += [(10.5, "V", ROW3, None)]
        seq += [(ROW2, "H", ROW, None)]
    elif mode == "nest":                    # top-down: 56.34 row, 10.5, 51.6 row, pins
        seq += [(ROW3, "H", ROW, None)]
        seq += [(10.5, "V", ROW3, None)]
        seq += [(ROW2, "H", ROW, None)]
        seq += [(u, "V", ROW2, None) for u in PIN]
    else:                                   # row 51.6 before both
        seq += [(ROW2, "H", ROW, None)]
        seq += [(u, "V", ROW2, None) for u in PIN]
        seq += [(ROW3, "H", ROW2, None)]
        seq += [(10.5, "V", ROW3, None)]
    seq += [(11.5, "H", None, ROW)]
    return seq


def report(regions, cells):
    ra = sorted(round(abs(paving._area(c)), 2) for c in cells)
    ga = A.areas(regions)
    rb = [(round(float(c[:, 0].min()), 1), round(float(c[:, 0].max()), 1),
           round(float(c[:, 1].min()), 1), round(float(c[:, 1].max()), 1)) for c in cells]
    pool, hit, bad = list(rb), 0, []
    for r in regions:
        pts = max(r, key=lambda x: abs(paving._area(x["pts"])))["pts"]
        b = (round(float(pts[:, 0].min()), 1), round(float(pts[:, 0].max()), 1),
             round(float(pts[:, 1].min()), 1), round(float(pts[:, 1].max()), 1))
        got = None
        for i, x in enumerate(pool):
            if all(abs(p - q) <= 0.2 for p, q in zip(b, x)):
                got = i
                break
        if got is None:
            bad.append((b, abs(paving._area(r[0]["pts"]))))
        else:
            hit += 1
            pool.pop(got)
    print("\ncells %d / %d   box match %d   area %.1f / %.1f   paired %d"
          % (len(ga), len(ra), hit, sum(ga), sum(ra), A.pair(ga, ra)))
    for b, a in sorted(bad):
        print("  XX ours u %7.2f-%7.2f v %6.2f-%6.2f  %8.2f" % (b[0], b[1], b[2], b[3], a))
    print("  unmatched ref (first 8):")
    for x in pool[:8]:
        print("    ref u %7.2f-%7.2f v %6.2f-%6.2f" % x)


def main():
    mode = "pin" if "base" in sys.argv else ("nest" if "nest" in sys.argv else "inter")
    region, cells, cols, rows_ = CR.reference(42)
    regions = [region]
    for position, axis, lo, hi in sequence(mode):
        band = (lo, hi) if (lo is not None or hi is not None) else None
        n = paving._apply(regions, position, axis, band)
        print("%s %7.2f  band %8s-%-8s cut %2d -> %2d"
              % (axis, position, "%.2f" % lo if lo is not None else "-inf",
                 "%.2f" % hi if hi is not None else "inf", n, len(regions)))
    report(regions, cells)


if __name__ == "__main__":
    main()
