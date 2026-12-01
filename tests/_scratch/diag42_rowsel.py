"""Which row is the "top row" of the plan?  Measure the material along each one.

`plan()` puts the B phase at `max(rows)`.  On face 42 the rows are 11.5, 46.85,
51.6, 56.34, so B lands at 56.34 -- which in the reference cuts a single stretch
at the far right (226-261.5).  The reference's split row is 46.85, the one that
runs the full width.  The candidate measure: total length of *material* (not
hole) along the row, inside the face's outer u range.  This prints, per face:

    row     span of material        material length   holes straddling it

and, for each vertical, whether any opening sits below the row and straddles it
(the candidate for "this vertical waits for the row").

    python tests/_scratch/diag42_rowsel.py            # faces 288, 42, 155
    python tests/_scratch/diag42_rowsel.py 42
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar  # noqa: E402
import cross_row as CR  # noqa: E402
import other_faces as O  # noqa: E402
from forgebridge import paving  # noqa: E402


def intervals(region, v, u_lo, u_hi):
    """The stretches of material a row at depth ``v`` crosses, left to right.

    Walks the outer ring's u extent and removes the interior of every opening
    whose v range straddles ``v``.  Outer-ring boundary undulation is not in
    play on these faces (the outer ring is a rectangle), so the outer extent is
    the material's extent.
    """
    cuts = []
    for o in paving.openings(region):
        if o["v0"] < v < o["v1"]:
            cuts.append((o["u0"], o["u1"]))
    cuts.sort()
    out, cur = [], u_lo
    for a, b in cuts:
        if a > cur:
            out.append((cur, min(a, u_hi)))
        cur = max(cur, b)
    if cur < u_hi:
        out.append((cur, u_hi))
    return [(a, b) for a, b in out if b - a > 1e-9]


def main():
    wants = [int(a) for a in sys.argv[1:] if a.isdigit()] or [288, 42, 155]
    for index in wants:
        region, cells, cols, rows_ = CR.reference(index)
        outer = max(region, key=lambda r: abs(paving._area(r["pts"])))["pts"]
        u_lo, u_hi = float(outer[:, 0].min()), float(outer[:, 0].max())
        print("face %d  verticals %d  rows %s" % (
            index, len(cols), " ".join("%.2f" % v for v in rows_)))
        table = []
        for v in sorted(rows_):
            iv = intervals(region, v, u_lo, u_hi)
            length = sum(b - a for a, b in iv)
            table.append((length, v, iv))
        for length, v, iv in sorted(table, reverse=True):
            print("  v %7.3f  len %8.2f  %2d stretches  %s" % (
                v, length, len(iv),
                " ".join("%.2f-%.2f" % s for s in iv[:8])
                + (" ..." if len(iv) > 8 else "")))
        best = max(table)[1]
        print("  -> longest material row: %.3f   (max(rows) = %.3f)" % (best, max(rows_)))
        below = []
        for u in cols:
            hit = [o for o in paving.openings(region)
                   if o["v1"] <= best + 1e-9 and o["u0"] < u < o["u1"]]
            below.append((u, len(hit)))
        print("  verticals with an opening below %.3f straddling them:" % best)
        print("    " + " ".join("%.2f:%d" % (u, n) for u, n in below))
        print("    none below -> %s" % " ".join(
            "%.2f" % u for u, n in below if n == 0))


if __name__ == "__main__":
    main()
