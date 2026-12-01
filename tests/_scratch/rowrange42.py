"""A row is cut only over part of the face: 51.6 over u 100-226, 56.34 over u 226-.

The 30 reference cells of face 42 put the row 51.6 as an edge only on u 100-126
and 184-226 (the cells there are 46.85-51.60 plus 51.60-63.60), and the row
56.34 only on 226-261.5.  Everywhere else the upper band is full strips
46.85-63.60 and the row is not there at all.  Both numbers that bound those
windows (100, 226) are *vertical positions* -- the same 6 that carry the whole
height -- so the window is not a free parameter.

So this is §72.5 read the other way round: instead of the row going first, the
row goes *only where it exists*.  A piece is cut by a row when its own u extent
lies inside the row's window.

    python tests/_scratch/rowrange42.py          # 51.6 over (100,226), 56.34 over (226,None)
    python tests/_scratch/rowrange42.py wide     # no windows, for the comparison
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import cross_row as CR  # noqa: E402
import inter42 as I  # noqa: E402
from forgebridge import paving  # noqa: E402


def apply_uv(regions, position, axis, vband, uband):
    cut = 0
    for k in range(len(regions) - 1, -1, -1):
        region = regions[k]
        if len(region) <= 1:
            continue
        v0, v1 = paving._extent(region)
        if vband is not None:
            if vband[0] is not None and v0 < vband[0] - 1e-6:
                continue
            if vband[1] is not None and v1 > vband[1] + 1e-6:
                continue
        if uband is not None:
            pts = max(region, key=lambda r: abs(paving._area(r["pts"])))["pts"]
            u0, u1 = float(pts[:, 0].min()), float(pts[:, 0].max())
            if uband[0] is not None and u0 < uband[0] - 1e-6:
                continue
            if uband[1] is not None and u1 > uband[1] + 1e-6:
                continue
        left, right = paving.split(region, position, axis)
        if not left or not right:
            continue
        regions.pop(k)
        regions.extend(paving.pieces(left))
        regions.extend(paving.pieces(right))
        cut += 1
    return cut


def sequence(wide):
    both = (25.75, 35.25, 100.0, 126.0, 184.0, 226.0)
    row = 46.85
    seq = [(u, "V", None, None, None) for u in both]
    seq += [(row, "H", None, None, None)]
    seq += [(u, "V", None, row, None) for u in (72.0, 156.0)]
    seq += [(u, "V", row, None, None)
            for u in (5.75, 45.75, 65.75, 95.75, 135.7, 155.75, 185.75)]
    seq += [(56.34, "H", row, None, None if wide else (226.0, None))]
    seq += [(10.5, "V", 56.34, None, None)]
    seq += [(51.6, "H", row, None, None if wide else (100.0, 226.0))]
    seq += [(u, "V", 51.6, None, None) for u in (115.75, 205.75)]
    seq += [(11.5, "H", None, row, None)]
    return seq


def main():
    wide = "wide" in sys.argv
    region, cells, cols, rows_ = CR.reference(42)
    regions = [region]
    for position, axis, lo, hi, ub in sequence(wide):
        n = apply_uv(regions, position, axis,
                     (lo, hi) if (lo is not None or hi is not None) else None, ub)
        print("%s %7.2f  u %8s-%-8s cut %2d -> %2d"
              % (axis, position, "%.2f" % ub[0] if ub and ub[0] is not None else "-inf",
                 "%.2f" % ub[1] if ub and ub[1] is not None else "inf", n, len(regions)))
    I.report(regions, cells)


if __name__ == "__main__":
    main()
