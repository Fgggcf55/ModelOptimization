"""Section 82: a row is a *segment* across the face, not a decision per piece.

288 settles the shape of the thing.  Its row 55.80 must cut the piece
u 304.50-344.50, where the line meets material exactly once (a single 9.8 mm
strip, hits 2) -- the reference cells there are `304.50-344.50 v 15.70-55.80`
and `278.00-344.50 v 55.80-75.00`, i.e. the row runs straight on from the
piece next door.  A per-piece "does this row have work to do here" test can
never return that answer, which is why every such gate (77, 78, 80, 81, 82)
ends up under-cutting 288.

So the row is a *segment*: it exists over some u interval, and a piece is cut
when the segment reaches it.  On 42 the four rows are not full width (46.85 is;
51.6 only over 100-126 and 184-226; 56.34 only over 226-261.5; 11.5 over 0-72),
and this script lays them out against the only u structure the face has -- the
six verticals that carry the whole height (25.75 35.25 100 126 184 226) and the
two plate edges.

For every (row, gap) cell it prints whether the reference cuts there, and what
the gap holds at that v: how many openings straddle the row, how many of those
no vertical inside the gap cuts, and whether the row sits on an opening's edge
(a tangency) rather than through it.

    ./runtime/python.exe tests/_scratch/rowseg42.py
    ./runtime/python.exe tests/_scratch/rowseg42.py holes   # the openings of each gap
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import cross_row as CR  # noqa: E402
import boundary_hits as B  # noqa: E402
from forgebridge import paving  # noqa: E402

FULL = (25.75, 35.25, 100.0, 126.0, 184.0, 226.0)      # the six that carry the height
ROWS = (11.5, 46.85, 51.6, 56.34)
TOL = 1e-6


def gaps(lo, hi):
    xs = [lo] + list(FULL) + [hi]
    return [(xs[i], xs[i + 1]) for i in range(len(xs) - 1)]


def state(ops, v, g0, g1, verts):
    """What the gap holds on the line: openings and whether a vertical cuts them."""
    st, free, pins = [], [], 0
    for o in ops:
        if not (o["v0"] < v - TOL and o["v1"] > v + TOL):
            continue
        if o["u1"] <= g0 + TOL or o["u0"] >= g1 - TOL:
            continue
        cut = [u for u in verts if o["u0"] + TOL < u < o["u1"] - TOL]
        st.append(o)
        if not cut:
            free.append(o)
        if abs(o["v1"] - o["v0"]) < 2.0:
            pins += 1
    return st, free, pins


def main():
    region, cells, cols, rows_ = CR.reference(42)
    ops = paving.openings(region)
    outer = paving._outer(region)
    lo, hi = float(outer[:, 0].min()), float(outer[:, 0].max())
    holes = "holes" in sys.argv
    print("face 42   plate u %.2f-%.2f   verticals %s"
          % (lo, hi, " ".join("%.2f" % c for c in cols)))
    print("%7s %14s %6s %5s %5s %5s %5s  %s"
          % ("v", "gap", "ref", "str", "free", "pin", "vert", "free openings"))
    for v in ROWS:
        truth = B.ref_rows(cells, v)
        for g0, g1 in gaps(lo, hi):
            cov = B.coverage(truth, g0, g1)
            st, free, pins = state(ops, v, g0, g1, cols)
            inside = [u for u in cols if g0 + TOL < u < g1 - TOL]
            cut = "CUT" if cov > 0.95 else ("part" if cov > 0.02 else "-")
            print("%7.2f %7.2f-%7.2f %6s %5d %5d %5d %5d  %s"
                  % (v, g0, g1, cut, len(st), len(free), pins, len(inside),
                     " ".join("%.1f-%.1f" % (o["u0"], o["u1"]) for o in free) or "-"))
            if holes:
                for o in st:
                    print("        hole %7.2f-%7.2f v %6.2f-%6.2f" %
                          (o["u0"], o["u1"], o["v0"], o["v1"]))
        print()


if __name__ == "__main__":
    main()
