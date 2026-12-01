"""Does one band per line suffice?  Feed every line the span it has in the reference.

`order_score.py` leaves three groups of cells unmatched and all three are about
one thing: a line that runs over a stretch it should not.  The measured spans
(`line_span.py`) say what each line's stretch is, so this is the necessity test:
if every line is applied inside its own measured band, and the rows go before the
verticals that live inside the bands they make, does the reference come out
exactly?

A "yes" means the remaining work is only *deriving* the bands; a "no" means the
band model itself is not the mechanism.

    python tests/_scratch/span_band.py
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import cross_row as CR  # noqa: E402
import diag42_area as A  # noqa: E402
from forgebridge import paving  # noqa: E402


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


# (position, axis, band lo, band hi) from line_span.py, in nesting order.
SEQ = (
    [(u, "V", None, None) for u in (25.75, 35.25, 100.0, 126.0, 184.0, 226.0)]
    + [(46.85, "H", None, None)]
    + [(72.0, "V", None, 46.85), (156.0, "V", None, 46.85)]
    + [(51.6, "H", 46.85, None), (56.34, "H", 46.85, None)]
    + [(u, "V", 46.85, 63.6) for u in (5.75, 45.75, 65.75, 95.75, 135.7, 155.75, 185.75)]
    + [(115.75, "V", 51.6, None), (205.75, "V", 51.6, None)]
    + [(10.5, "V", 56.35, None)]
    + [(11.5, "H", None, 46.85)]
)


def main():
    region, cells, cols, rows_ = CR.reference(42)
    regions = [region]
    for position, axis, lo, hi in SEQ:
        n = apply_band(regions, position, axis, lo, hi)
        print("%s %7.2f  band %s-%s  cut %2d -> %2d"
              % (axis, position, "%.2f" % lo if lo is not None else "-inf",
                 "%.2f" % hi if hi is not None else "inf", n, len(regions)))
    ra = sorted(round(abs(paving._area(c)), 2) for c in cells)
    ga = A.areas(regions)
    rb = [(round(float(c[:, 0].min()), 1), round(float(c[:, 0].max()), 1),
           round(float(c[:, 1].min()), 1), round(float(c[:, 1].max()), 1)) for c in cells]
    pool, hit = list(rb), 0
    bad = []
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
        print("  XX u %7.2f-%7.2f v %6.2f-%6.2f  %8.2f" % (b[0], b[1], b[2], b[3], a))
    print("unmatched ref:")
    for x in pool:
        print("  u %7.2f-%7.2f v %6.2f-%6.2f" % x)


if __name__ == "__main__":
    main()
