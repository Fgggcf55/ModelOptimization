"""Is a walk any different from a split, read on the outlines?

Section 70 read 47 real segments on row 46.85 and 37 on 56.34, and took that as
"the row stops at every pin".  A split through a hole also produces edges that
stop at the hole: the ring is cut at the two crossing points and the chord closes
it, so the cell's outline has a segment up to one side of the hole and another
from the far side.  The area is identical either way -- the hole is not material.

So run the same edge reading on *our* cells.  If our rows already come out in
dozens of short segments, the walk adds nothing measurable and the count
difference is not the walk's business.

    python tests/_scratch/walk_seg.py            # plain plan
    python tests/_scratch/walk_seg.py clip       # rows clipped to their range
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import diag42_steps as D  # noqa: E402
import walk_rows as W  # noqa: E402
from forgebridge import paving  # noqa: E402


def main():
    region, cells, cols, rows_ = D.load(42)
    clip = "clip" in sys.argv
    if clip:
        got, log, _ = W.run(42, False)
    else:
        got = paving.decompose(region, cols, rows_)
    mine = [max(p, key=lambda r: abs(paving._area(r["pts"])))["pts"] for p in got]
    for row in rows_:
        ra, rm = D.segments(cells, row)
        ga, gm = D.segments(mine, row)
        print("\nrow %.2f   ref %3d edges / %2d segments    ours %3d edges / %2d segments"
              % (row, len(ra), len(rm), len(ga), len(gm)))
        print("   ref  " + " ".join("%.1f-%.1f" % s for s in rm))
        print("   ours " + " ".join("%.1f-%.1f" % s for s in gm))


if __name__ == "__main__":
    main()
