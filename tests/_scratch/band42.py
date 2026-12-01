"""A cut lands in the piece it was chosen in: the C verticals only cut above the row.

`_apply` sends a line through every piece it crosses.  That is right for the
first batch, but the reference's ten deferred verticals exist *only above*
46.85: 10.5 must not cut the big hole at 9.3-22.7, because the 11.5 row is what
splits that hole (reference cells at u 0-25.75 are -4..11.5 and 11.5..46.85, and
no cell is bounded at u 10.5 below the row).

So a phase can carry a band: pieces wholly on one side of a depth.  The reading
is MoI's own recursion -- each piece is cut on its own, so a line chosen for the
upper piece never touches the lower one.  Sequence tried here:

    8 A verticals | row 46.85 | 10 C verticals above the row
    then the rows, each inside its own band

    python tests/_scratch/band42.py             # the sequence above
    python tests/_scratch/band42.py rowsfirst   # rows before the C verticals
    python tests/_scratch/band42.py full        # C verticals unrestricted (36)
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import cross_row as CR  # noqa: E402
import diag42_area as A  # noqa: E402
from forgebridge import paving  # noqa: E402

A_SET = (25.75, 35.25, 72.0, 100.0, 126.0, 156.0, 184.0, 226.0)
B_ROW = 46.85


def depth(region):
    """The piece's own v extent, from its outer ring."""
    outer = max(region, key=lambda r: abs(paving._area(r["pts"])))["pts"]
    return float(outer[:, 1].min()), float(outer[:, 1].max())


def apply_band(regions, position, axis, lo=None, hi=None):
    """Cut only the pieces whose extent lies inside ``lo..hi`` -- a band."""
    cut = 0
    for k in range(len(regions) - 1, -1, -1):
        region = regions[k]
        if len(region) <= 1:
            continue
        v0, v1 = depth(region)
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


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "band"
    region, cells, cols, rows_ = CR.reference(42)
    wait = [c for c in cols if min(abs(c - a) for a in A_SET) > 0.05]
    seq = [(u, "V", None) for u in A_SET]
    seq.append((B_ROW, "H", None))
    if mode == "full":
        seq += [(u, "V", None) for u in wait]
    elif mode == "rowsfirst":
        seq += [(56.34, "H", "up"), (51.6, "H", "up")]
        seq += [(u, "V", "up") for u in wait]
        seq += [(11.5, "H", "down")]
    else:
        seq += [(u, "V", "up") for u in wait]
        seq += [(56.34, "H", "up"), (51.6, "H", "up"), (11.5, "H", "down")]
    regions = [region]
    for position, axis, band in seq:
        if band == "up":
            n = apply_band(regions, position, axis, lo=B_ROW - 1e-6)
        elif band == "down":
            n = apply_band(regions, position, axis, hi=B_ROW + 1e-6)
        else:
            n = paving._apply(regions, position, axis)
        print("%s %7.2f %-4s cut %2d -> %2d pieces" % (axis, position, band or "", n, len(regions)))
    ra = sorted(round(abs(paving._area(c)), 2) for c in cells)
    ga = A.areas(regions)
    print("\n%s: cells %d / %d   area %.1f / %.1f   paired %d"
          % (mode, len(ga), len(ra), sum(ga), sum(ra), A.pair(ga, ra)))
    print("ours " + " ".join("%.1f" % x for x in ga))


if __name__ == "__main__":
    main()
