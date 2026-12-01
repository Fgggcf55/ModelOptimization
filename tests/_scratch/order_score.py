"""Where the 30 cells differ from the reference: box match, not area pairing.

With the corrected spans face 42 now yields exactly 30 cells, but only fifteen of
them sit on a reference box.  The differences are all in the upper band, and they
are about *order*: the reference's row 51.6 cuts the pieces at 100-126 and
184-226 (their bottom strip is one cell spanning u 100-126), and only then do
115.75 and 205.75 appear -- their measured span starts at 51.6.  So those two
verticals are chosen *inside* the pieces the row made, i.e. after it.

This script scores an order by how many cells land on a reference box (<=0.2 mm
on all four sides), which is a much sharper count than the area pairing, and
prints the leftovers.

    python tests/_scratch/order_score.py            # all variants
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import cross_row as CR  # noqa: E402
import diag42_area as A  # noqa: E402
from forgebridge import paving  # noqa: E402

BOTH = (25.75, 35.25, 100.0, 126.0, 184.0, 226.0)
BELOW = (72.0, 156.0)
LONG = (5.75, 45.75, 65.75, 95.75, 135.7, 155.75, 185.75)   # 46.85 -> 63.6
SHORT = (115.75, 205.75)                                    # 51.6 -> ~59
PIN = (10.5,)                                               # 56.35 -> 63.6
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


def boxes_of(regions):
    out = []
    for r in regions:
        pts = max(r, key=lambda x: abs(paving._area(x["pts"])))["pts"]
        out.append((round(float(pts[:, 0].min()), 1), round(float(pts[:, 0].max()), 1),
                    round(float(pts[:, 1].min()), 1), round(float(pts[:, 1].max()), 1)))
    return out


def score(regions, ref_boxes):
    pool = list(ref_boxes)
    hit = 0
    for b in boxes_of(regions):
        for i, r in enumerate(pool):
            if all(abs(x - y) <= 0.2 for x, y in zip(b, r)):
                hit += 1
                pool.pop(i)
                break
    return hit


def run(name, seq, cells):
    region, _, _, _ = CR.reference(42)
    regions = [region]
    for position, axis, lo, hi in seq:
        apply_band(regions, position, axis, lo, hi)
    ref_boxes = []
    for c in cells:
        ref_boxes.append((round(float(c[:, 0].min()), 1), round(float(c[:, 0].max()), 1),
                          round(float(c[:, 1].min()), 1), round(float(c[:, 2 - 1].max()) if False else float(c[:, 1].max()), 1)))
    ref_boxes = [(round(float(c[:, 0].min()), 1), round(float(c[:, 0].max()), 1),
                  round(float(c[:, 1].min()), 1), round(float(c[:, 1].max()), 1)) for c in cells]
    hit = score(regions, ref_boxes)
    ra = sorted(round(abs(paving._area(c)), 2) for c in cells)
    ga = A.areas(regions)
    print("%-12s cells %2d / %2d   box match %2d   area paired %2d"
          % (name, len(ga), len(ra), hit, A.pair(ga, ra)))
    return regions


def main():
    region, cells, cols, rows_ = CR.reference(42)
    head = [(u, "V", None, None) for u in BOTH] + [(ROW, "H", None, None)]
    head += [(u, "V", None, ROW) for u in BELOW]

    seq_a = (head
             + [(u, "V", ROW, None) for u in LONG + SHORT + PIN]
             + [(56.34, "H", ROW, None), (51.6, "H", ROW, None), (11.5, "H", None, ROW)])
    run("verticals", seq_a, cells)

    seq_b = (head
             + [(u, "V", ROW, None) for u in LONG]
             + [(51.6, "H", ROW, None)]
             + [(u, "V", 51.6, None) for u in SHORT]
             + [(56.34, "H", ROW, None)]
             + [(10.5, "V", 56.34, None)]
             + [(11.5, "H", None, ROW)])
    run("row51first", seq_b, cells)

    seq_c = (head
             + [(u, "V", ROW, None) for u in LONG]
             + [(56.34, "H", ROW, None)]
             + [(10.5, "V", 56.34, None)]
             + [(51.6, "H", ROW, None)]
             + [(u, "V", 51.6, None) for u in SHORT]
             + [(11.5, "H", None, ROW)])
    run("row56first", seq_c, cells)


if __name__ == "__main__":
    main()
