"""Section 83.5: replay 42 with the "ring + chord" row gate and count cells.

The gate (§83.3) is: a piece is cut by a row iff it holds at least one ring and
the row either meets material in two or more stretches or meets it in one
stretch that spans the piece's whole width at that v.  Nothing in it is a
coordinate: no 100, no 226, no window.

If 42 lands on 30 cells with 30 inside their boxes, the only thing left in the
golden order that is still unexplained is the order itself, not the gate.

    ./runtime/python.exe tests/_scratch/gate43.py
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import cross_row as CR  # noqa: E402
import orders42 as O42  # noqa: E402
import weld42 as W  # noqa: E402
import rowseg43 as S  # noqa: E402
import inter42 as I  # noqa: E402
from forgebridge import paving  # noqa: E402

TOL = 1e-6


def apply_rule(regions, v):
    from boundary_hits import crossings, segments
    cut = 0
    for k in range(len(regions) - 1, -1, -1):
        region = regions[k]
        if len(region) <= 1:
            continue
        v0, v1 = paving._extent(region)
        if not (v0 < v - TOL and v1 > v + TOL):
            continue
        xs = crossings(region, v)
        seg = segments(xs)
        width = (max(xs) - min(xs)) if xs else 0.0
        e = dict(rings=len(region) - 1, seg=seg, width=width)
        if not S.rule3(e):
            continue
        left, right = paving.split(region, v, "H")
        if not left or not right:
            continue
        regions.pop(k)
        regions.extend(paving.pieces(left))
        regions.extend(paving.pieces(right))
        cut += 1
    return cut


def main():
    region, cells, cols, rows_ = CR.reference(42)
    regions = [region]
    seq = O42.seq_window(lo105=O42.ROW)
    seq = [t for t in seq if not (t[1] == "V" and abs(t[0] - 185.75) < 1e-9)]
    at = max(k for k, t in enumerate(seq)
             if t[1] == "V" and abs(t[0] - 115.75) < 1e-9)
    seq.insert(at + 1, (185.75, "V", O42.ROW2, None, None))
    if "no56" in sys.argv:
        seq = [t for t in seq if not (t[1] == "H" and abs(t[0] - 56.34) < 0.01)]
    if "no51" in sys.argv:
        seq = [t for t in seq if not (t[1] == "H" and abs(t[0] - 51.60) < 0.01)]
    for position, axis, vlo, vhi, ub in seq:
        if axis == "H":
            n = apply_rule(regions, position)
        else:
            n = W.apply_uv(regions, position, axis,
                           (vlo, vhi) if (vlo is not None or vhi is not None) else None,
                           ub, False)
        print("42  %s %7.2f  cut %2d -> %3d pieces" % (axis, position, n, len(regions)))
    I.report(regions, cells)


if __name__ == "__main__":
    main()
