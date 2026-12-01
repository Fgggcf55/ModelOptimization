"""Face 42, cell by cell: what we make, what the reference has, and the gap.

`pieces_comp.py` gives the counts; the counts say almost nothing on this face
because the two cell sets barely intersect.  So print the two sets in uv order
and mark each of ours as shared or extra, then the ones we are missing.  The
shape of the difference is the question: if ours are narrower the rows cut too
much, if ours are taller a row is missing, and if they are offset the reading
frame is wrong.
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import pieces_comp as P
from forgebridge import paving


def main():
    index, level = (int(sys.argv[1]) if len(sys.argv) > 1 else 42,
                    float(sys.argv[2]) if len(sys.argv) > 2 else 2.5)
    region, cols, rows_, wait, theirs = P.setup(index, level)
    order = P.order_rows_first if "--288" not in sys.argv else P.order_288
    got, log = P.run(region, cols, rows_, wait, order, True)
    mine = paving.boxes(got)

    print("cols ", " ".join("%.2f" % c for c in cols))
    print("rows ", " ".join("%.2f" % r for r in rows_))
    print("wait ", " ".join("%.2f" % w for w in wait))
    print("order", "  ".join("%s%.2f/%d" % (a, p, n) for a, p, _, n in log))
    print("\nmine %d  ref %d  shared %d"
          % (len(mine), len(theirs), len(set(mine) & theirs)))

    print("\n-- ours (x = extra)")
    for b in sorted(mine):
        print("  %s u %7.2f-%7.2f  v %6.2f-%6.2f"
              % ("x" if b not in theirs else " ", b[0], b[1], b[2], b[3]))

    print("\n-- missing (reference cells we do not make)")
    for b in sorted(theirs - set(mine)):
        print("   u %7.2f-%7.2f  v %6.2f-%6.2f" % b)


if __name__ == "__main__":
    main()
