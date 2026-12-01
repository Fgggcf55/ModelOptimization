"""MoI's exit is an edge count, not a ring count: a notched cell can still be cut.

`_apply` skips any piece with one ring.  On these faces that is too early: once a
vertical has cut a pin, the piece is one ring but its outline is no longer a
rectangle -- and the reference does keep cutting it (face 42: 5.75-25.75 is one
ring and still gets 10.5 through it; the squares are still holes until a row
opens them).

MoI's own exit is `if (edgeCount < 5)`: a rectangle has four edges and is done,
anything with a notch or a hole has more.  So the gate here counts boundary
edges.  This script runs face 42 with per-vertical bands plus that gate, and
then faces 288 / 155 with the plain plan to check the gate does not reopen them.

    python tests/_scratch/edge_gate.py 42
    python tests/_scratch/edge_gate.py 288 155
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import cross_row as CR  # noqa: E402
import diag42_area as A  # noqa: E402
from forgebridge import paving  # noqa: E402

# Reference spans, read off the 30 cells (spec 72.1): below only, both, above only.
BOTH = (25.75, 35.25, 100.0, 126.0, 184.0, 226.0)
BELOW = (72.0, 156.0)
ABOVE = (5.75, 10.5, 45.75, 65.75, 95.75, 115.75, 135.7, 155.75, 185.75, 205.75)
ROW = 46.85


def edges(region):
    return sum(len(r["pts"]) for r in region)


def apply_gate(regions, position, axis, gate=5, lo=None, hi=None):
    """Cut with the edge-count gate and an optional band."""
    cut = 0
    for k in range(len(regions) - 1, -1, -1):
        region = regions[k]
        if edges(region) < gate:
            continue
        if lo is not None or hi is not None:
            outer = max(region, key=lambda r: abs(paving._area(r["pts"])))["pts"]
            v0, v1 = float(outer[:, 1].min()), float(outer[:, 1].max())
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


def run42(gate):
    region, cells, cols, rows_ = CR.reference(42)
    seq = ([(u, "V", None, None) for u in BOTH]
           + [(ROW, "H", None, None)]
           + [(u, "V", None, ROW) for u in BELOW]
           + [(u, "V", ROW, None) for u in ABOVE]
           + [(56.34, "H", ROW, None), (51.6, "H", ROW, None), (11.5, "H", None, ROW)])
    regions = [region]
    for position, axis, lo, hi in seq:
        n = apply_gate(regions, position, axis, gate, lo, hi)
        band = ("up" if lo is not None else ("down" if hi is not None else ""))
        print("%s %7.2f %-4s cut %2d -> %2d" % (axis, position, band, n, len(regions)))
    ra = sorted(round(abs(paving._area(c)), 2) for c in cells)
    ga = A.areas(regions)
    print("42 gate=%d  cells %d / %d  area %.1f / %.1f  paired %d"
          % (gate, len(ga), len(ra), sum(ga), sum(ra), A.pair(ga, ra)))


def run_plain(index, gate):
    region, cells, cols, rows_ = CR.reference(index)
    regions = [region]
    for position, axis, _ in paving.plan(rows_, cols):
        apply_gate(regions, position, axis, gate)
    ra = sorted(round(abs(paving._area(c)), 2) for c in cells)
    ga = A.areas(regions)
    print("face %d gate=%d  cells %d / %d  paired %d"
          % (index, gate, len(ga), len(ra), A.pair(ga, ra)))


def main():
    wants = [int(a) for a in sys.argv[1:] if a.isdigit()] or [42]
    for index in wants:
        if index == 42:
            run42(5)
        else:
            run_plain(index, 5)


if __name__ == "__main__":
    main()
