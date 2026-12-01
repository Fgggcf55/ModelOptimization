"""Split the verticals into two sets around row 46.85.

Face 42's reference has ten verticals that exist only above 46.85 (5.75, 10.5,
45.75, 65.75, 95.75, 115.75, 135.7, 155.75, 185.75, 205.75) and eight that run
both bands (25.75, 35.25, 72, 100, 126, 156, 184, 226).  In our plan every
vertical lands in phase A, so 155.75 and 156.0 both cut the bottom and shave
0.25-wide strips (four cells with areas 1.8 / 7.8 / 0.8 / 1.6), and 10.5 cuts the
big hole at 9.3-22.7 so nothing is left for the 11.5 row to do (it cuts 0).

The order that gives both facts at once is: the eight, then 46.85, then the ten,
then the rows above.  That is `wait`, with the wait set larger than 288's two.

    python tests/_scratch/seq42.py          # eight -> 46.85 -> ten -> 56.34 -> 51.6 -> 11.5
    python tests/_scratch/seq42.py clip     # same, rows clipped to their range
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import cross_row as CR  # noqa: E402
import walk_rows as W  # noqa: E402
from forgebridge import paving  # noqa: E402

A_SET = (25.75, 35.25, 72.0, 100.0, 126.0, 156.0, 184.0, 226.0)


def main():
    clip = "clip" in sys.argv
    region, cells, cols, rows_ = CR.reference(42)
    wait = [c for c in cols if min(abs(c - a) for a in A_SET) > 0.05]
    seq = ([(u, "V") for u in A_SET] + [(46.85, "H")] + [(u, "V") for u in wait]
           + [(56.34, "H"), (51.6, "H"), (11.5, "H")])
    regions = [region]
    log = []
    for position, axis in seq:
        if axis == "H" and clip:
            n = W.apply_row(regions, position, axis)
        else:
            n = paving._apply(regions, position, axis)
        log.append((axis, position, n))
        print("%s %.2f cut %d -> %d pieces" % (axis, position, n, len(regions)))
    ra = sorted(round(abs(paving._area(c)), 2) for c in cells)
    import diag42_area as A
    ga = A.areas(regions)
    print("\ncells %d / %d   area %.1f / %.1f   paired %d"
          % (len(ga), len(ra), sum(ga), sum(ra), A.pair(ga, ra)))
    print("ours " + " ".join("%.1f" % x for x in ga))


if __name__ == "__main__":
    main()


def boxes():
    region, cells, cols, rows_ = CR.reference(42)
    wait = [c for c in cols if min(abs(c - a) for a in A_SET) > 0.05]
    seq = ([(u, "V") for u in A_SET] + [(46.85, "H")] + [(u, "V") for u in wait]
           + [(56.34, "H"), (51.6, "H"), (11.5, "H")])
    regions = [region]
    for position, axis in seq:
        paving._apply(regions, position, axis)
    theirs = set(paving.boxes([[{"pts": c}] for c in cells]))
    for b in sorted(paving.boxes(regions)):
        print("  %s u %7.2f-%7.2f v %6.2f-%6.2f" % (" " if b in theirs else "x",
                                                    b[0], b[1], b[2], b[3]))
