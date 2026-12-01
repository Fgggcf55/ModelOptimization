"""Section 77: the two rows of face 42, derived without the numbers 100 / 226.

Section 76 closed the vertical side: a vertical cuts only the pieces that still
hold *its* opening whole.  The rows were left as measured windows.  This script
tries two per-piece predicates instead of a window:

  row 51.6   cut a piece iff it holds a complete opening wholly **above** the
             row (a pin band that no vertical has pierced).  The pieces that
             hold only openings straddling 51.6 (the 9.5 squares) are the ones
             the row must walk through, and they are not cut.

  row 56.34  cut a piece iff its u extent reaches the plate's right edge -- the
             strip above the band is a single column there, and the row that
             closes it can only be anchored on the plate boundary.

    python tests/_scratch/rowrule42.py            # both predicates
    python tests/_scratch/rowrule42.py above      # 51.6 only
    python tests/_scratch/rowrule42.py edge       # 56.34 only
    python tests/_scratch/rowrule42.py window     # the measured windows, for reference
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import cross_row as CR  # noqa: E402
import derive42 as D  # noqa: E402
import orders42 as O  # noqa: E402
import weld42 as W  # noqa: E402
from forgebridge import paving  # noqa: E402

PLATE_EDGE = 0.02


def boxof(region):
    pts = max(region, key=lambda r: abs(paving._area(r["pts"])))["pts"]
    return (float(pts[:, 0].min()), float(pts[:, 0].max()),
            float(pts[:, 1].min()), float(pts[:, 1].max()))


def holds_above(region, v):
    return any(o["v0"] > v + 1e-6 for o in paving.openings(region))


def touches_right(region, umax):
    return boxof(region)[1] > umax - PLATE_EDGE


def apply_row(regions, position, umax, mode):
    cut = 0
    for k in range(len(regions) - 1, -1, -1):
        region = regions[k]
        if len(region) <= 1:
            continue
        if mode == "above" and not holds_above(region, position):
            continue
        if mode == "edge" and not touches_right(region, umax):
            continue
        left, right = paving.split(region, position, "H")
        if not left or not right:
            continue
        regions.pop(k)
        regions.extend(paving.pieces(left))
        regions.extend(paving.pieces(right))
        cut += 1
    return cut


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "both"
    region, cells, cols, rows_ = CR.reference(42)
    umax = float(max(float(c[:, 0].max()) for c in cells))
    feat = D.features(region, cols, rows_)

    def key(pos, axis):
        return min((k for k in feat if k[0] == axis),
                   key=lambda k: abs(k[1] - float(pos)))

    seq = O.seq_window(lo105=O.ROW)
    seq = [t for t in seq if not (t[1] == "V" and abs(t[0] - 185.75) < 1e-9)]
    at = max(k for k, t in enumerate(seq)
             if t[1] == "V" and abs(t[0] - 115.75) < 1e-9)
    seq.insert(at + 1, (185.75, "V", O.ROW2, None, None))
    regions = [region]
    for pos, axis, vlo, vhi, ub in seq:
        tied = [(round(o["u0"], 3), round(o["u1"], 3),
                 round(o["v0"], 3), round(o["v1"], 3)) for _, o in feat[key(pos, axis)]]
        if axis == "V":
            n = D.apply_rule(regions, pos, axis, tied, "any")
        elif pos in (51.6, 56.34) and mode != "window":
            this = "above" if abs(pos - 51.6) < 1e-6 else "edge"
            if mode != "both" and mode != this:
                n = 0
            else:
                n = apply_row(regions, pos, umax, this)
        else:
            n = W.apply_uv(regions, pos, axis,
                           (vlo, vhi) if (vlo is not None or vhi is not None) else None,
                           ub, False)
        print("%s %7.2f  cut %2d -> %2d" % (axis, pos, n, len(regions)))

    ours = sorted((round(boxof(r)[0], 2), round(boxof(r)[1], 2),
                   round(boxof(r)[2], 2), round(boxof(r)[3], 2)) for r in regions)
    ref = sorted((round(float(c[:, 0].min()), 2), round(float(c[:, 0].max()), 2),
                  round(float(c[:, 1].min()), 2), round(float(c[:, 1].max()), 2))
                 for c in cells)
    print("cells %d ref %d" % (len(ours), len(ref)))
    bad = [o for o in ours if o not in ref]
    miss = [r for r in ref if r not in ours]
    print("unmatched ours %d ref %d" % (len(bad), len(miss)))
    for b in bad:
        print("  + %s" % (b,))
    for b in miss:
        print("  - %s" % (b,))


if __name__ == "__main__":
    main()
