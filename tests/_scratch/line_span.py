"""How far each cut line really runs: read the spans off the reference cells.

Section 71.1 split face 42's eighteen verticals into "eight that span both bands
and ten that only exist above 46.85" by looking at cell boxes.  That reading is
wrong for at least two of them: the reference cell at u 65.75-95.75 runs across
u = 72 without a break, so 72 does not exist above the row; same for 156 inside
155.75-184.  Boxes hide this because a cell that *ends* at a line looks the same
as one that passes over it.

So measure the edges instead: for every reference cell, every boundary segment
that lies on u = p (or v = p) contributes its extent.  The union of those
extents is the span of that line -- where MoI actually cut.

    python tests/_scratch/line_span.py 42
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import cross_row as CR  # noqa: E402

TOL = 0.02


def spans(cells, axis, positions):
    """Union of the extents of the cell edges lying on each position."""
    out = {}
    for p in positions:
        segs = []
        for ring in cells:
            n = len(ring)
            for i in range(n):
                a, b = ring[i], ring[(i + 1) % n]
                if axis == "V":
                    if abs(a[0] - p) <= TOL and abs(b[0] - p) <= TOL:
                        segs.append((min(a[1], b[1]), max(a[1], b[1])))
                else:
                    if abs(a[1] - p) <= TOL and abs(b[1] - p) <= TOL:
                        segs.append((min(a[0], b[0]), max(a[0], b[0])))
        segs = [(a, b) for a, b in segs if b - a > 1e-6]
        segs.sort()
        merged = []
        for a, b in segs:
            if merged and a <= merged[-1][1] + 1e-6:
                merged[-1] = (merged[-1][0], max(merged[-1][1], b))
            else:
                merged.append((a, b))
        out[p] = merged
    return out


def main():
    index = int(sys.argv[1]) if len(sys.argv) > 1 else 42
    region, cells, cols, rows_ = CR.reference(index)
    print("face %d: %d cells, %d verticals, %d rows" % (index, len(cells), len(cols), len(rows_)))
    print("\nverticals (u) -> v spans")
    for p, m in sorted(spans(cells, "V", cols).items()):
        total = sum(b - a for a, b in m)
        print("  u %7.2f  %d seg %7.2f long  %s" % (
            p, len(m), total, " ".join("%.2f-%.2f" % s for s in m)))
    print("\nrows (v) -> u spans")
    for p, m in sorted(spans(cells, "H", rows_).items()):
        total = sum(b - a for a, b in m)
        print("  v %7.2f  %d seg %7.2f long  %s" % (
            p, len(m), total, " ".join("%.2f-%.2f" % s for s in m)))


if __name__ == "__main__":
    main()
