"""Which sibling pieces share a vertex, and what the boundary does there.

A pinch (two cells joined only through a point) shows up as the ring *doubling
back* at the shared vertex: the edge in and the edge out point the same way.
A cut corner turns 90 degrees, a straight edge 0.  Print every shared-vertex
pair with both turns, so the threshold is read off the data.

    python tests/_scratch/pinch42.py
"""
import math
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import cross_row as CR  # noqa: E402
import orders42 as O  # noqa: E402
import rowrange42 as R  # noqa: E402
from forgebridge import paving  # noqa: E402

TOL = 1e-6


def turn_at(ring, i):
    """Degrees between the incoming and outgoing edge; 180 is a doubling back."""
    p, v, q = ring[i - 1], ring[i], ring[(i + 1) % len(ring)]
    a = (float(v[0] - p[0]), float(v[1] - p[1]))
    b = (float(q[0] - v[0]), float(q[1] - v[1]))
    la, lb = math.hypot(*a), math.hypot(*b)
    if la < 1e-12 or lb < 1e-12:
        return 0.0
    c = (a[0] * b[0] + a[1] * b[1]) / (la * lb)
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


def pairs(regions, label):
    print("\n== %s  %d pieces" % (label, len(regions)))
    out = []
    for x in range(len(regions)):
        for y in range(x + 1, len(regions)):
            r1 = max(regions[x], key=lambda r: abs(paving._area(r["pts"])))["pts"]
            r2 = max(regions[y], key=lambda r: abs(paving._area(r["pts"])))["pts"]
            hits = []
            for i, p in enumerate(r1):
                for j, q in enumerate(r2):
                    if abs(p[0] - q[0]) <= TOL and abs(p[1] - q[1]) <= TOL:
                        hits.append((i, j))
            if not hits:
                continue
            b1 = (float(r1[:, 0].min()), float(r1[:, 0].max()),
                  float(r1[:, 1].min()), float(r1[:, 1].max()))
            b2 = (float(r2[:, 0].min()), float(r2[:, 0].max()),
                  float(r2[:, 1].min()), float(r2[:, 1].max()))
            for i, j in hits:
                t1, t2 = turn_at(r1, i), turn_at(r2, j)
                out.append((max(t1, t2), t1, t2, hits.index((i, j)),
                            tuple(round(float(v), 2) for v in r1[i]), b1, b2))
    for m, t1, t2, k, p, b1, b2 in sorted(out, reverse=True):
        print("  n=%d pt %8.2f,%7.2f  turn %6.1f %6.1f | u %7.2f-%7.2f v %6.2f-%6.2f"
              " | u %7.2f-%7.2f v %6.2f-%6.2f"
              % (len(hits), p[0], p[1], t1, t2, b1[0], b1[1], b1[2], b1[3],
                 b2[0], b2[1], b2[2], b2[3]))


def main():
    region, cells, cols, rows_ = CR.reference(42)
    regions = [region]
    for position, axis, vlo, vhi, ub in O.seq_window(lo105=O.ROW):
        R.apply_uv(regions, position, axis,
                   (vlo, vhi) if (vlo is not None or vhi is not None) else None, ub)
        if axis == "H" or abs(position - 10.5) < 1e-9:
            pairs(regions, "%s %.2f" % (axis, position))


if __name__ == "__main__":
    main()
