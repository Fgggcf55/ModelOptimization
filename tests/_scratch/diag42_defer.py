"""For each candidate row: how many verticals have no opening below it.

`plan()` needs two derived things: which row is the B (split) row, and which
verticals wait for it.  The reference of face 42 answers both with 46.85 and a
set of ten.  Two measures are printed per row, because the first guess ("the row
with the most material") does not pick 46.85:

    material   total length of material along the row, and its span
    defer      how many verticals have *no* opening entirely below the row
               straddling them (the candidate C set), and which ones

The C set is compared with the reference's own 8 + 10 split so the reading can
be judged, not guessed.

    python tests/_scratch/diag42_defer.py            # 288, 42, 155
    python tests/_scratch/diag42_defer.py 42
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import cross_row as CR  # noqa: E402
import diag42_rowsel as R  # noqa: E402
import other_faces as O  # noqa: E402
from forgebridge import paving  # noqa: E402

REF_C = {42: (5.75, 10.5, 45.75, 65.75, 95.75, 115.75, 135.7, 155.75, 185.75, 205.75)}


def defer_set(region, cols, v):
    """The verticals with no opening entirely below ``v`` straddling them."""
    out = []
    for u in cols:
        below = [o for o in paving.openings(region)
                 if o["v1"] <= v + 1e-9 and o["u0"] < u < o["u1"]]
        if not below:
            out.append(u)
    return out


def main():
    wants = [int(a) for a in sys.argv[1:] if a.isdigit()] or [288, 42, 155]
    for index in wants:
        region, cells, cols, rows_ = CR.reference(index)
        outer = max(region, key=lambda r: abs(paving._area(r["pts"])))["pts"]
        u_lo, u_hi = float(outer[:, 0].min()), float(outer[:, 0].max())
        print("face %d  %d verticals  rows %s" % (
            index, len(cols), " ".join("%.2f" % v for v in rows_)))
        ref = REF_C.get(index)
        for v in sorted(rows_):
            iv = R.intervals(region, v, u_lo, u_hi)
            span = (iv[-1][1] - iv[0][0]) if iv else 0.0
            length = sum(b - a for a, b in iv)
            d = defer_set(region, cols, v)
            mark = ""
            if ref is not None:
                hit = len([u for u in d if min(abs(u - c) for c in ref) < 0.05])
                mark = "  refC %d/%d%s" % (hit, len(ref),
                                           "  EXACT" if hit == len(d) == len(ref) else "")
            print("  v %7.3f  mat %7.2f  span %7.2f  defer %2d%s"
                  % (v, length, span, len(d), mark))
            print("      " + " ".join("%.2f" % u for u in d))
        if ref is not None:
            print("  ref C (only above 46.85): " + " ".join("%.2f" % u for u in ref))
        print("  all verticals: " + " ".join("%.2f" % u for u in cols))


if __name__ == "__main__":
    main()
