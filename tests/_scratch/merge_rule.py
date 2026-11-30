"""Why does the reference keep 18 cells when 15 of its 26 adjacent pairs could merge?

The candidate rule under test: a merge is only allowed when the shared stretch is
a *complete* edge of both cells.  Anything else leaves a T-junction (one cell's
vertex sitting in the middle of the other's edge), which a n-gon mesher cannot
represent and must therefore refuse.

Run:  ./runtime/python.exe tests/_scratch/merge_rule.py
"""
import itertools
import math
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np

from cut_model import face_loops, reference_cells
from forgebridge import cad_cells as cc


def area(q):
    return 0.5 * abs(float(np.dot(q[:, 0], np.roll(q[:, 1], -1))
                           - np.dot(np.roll(q[:, 0], -1), q[:, 1])))


def key(p, nd=2):
    return (round(float(p[0]), nd), round(float(p[1]), nd))


def ring_keys(q, nd=2):
    """Ring vertices, rounding-tolerant, collinear points dropped."""
    pts = [np.array(p, dtype=float) for p in q]
    out = []
    n = len(pts)
    for i in range(n):
        a, b, c = pts[i - 1], pts[i], pts[(i + 1) % n]
        u = b - a
        v = c - b
        lu, lv = math.hypot(*u), math.hypot(*v)
        if lu < 1e-9 or lv < 1e-9:
            continue
        if abs(u[0] * v[1] - u[1] * v[0]) / (lu * lv) < 1e-6 and u @ v > 0:
            continue                                  # collinear, skip
        out.append((key(b, nd), (key(a, nd), key(c, nd))))
    return out


def edges_of(q, nd=2):
    """[(p, q, length)] with collinear runs merged."""
    pts = ring_keys(q, nd)
    return [(pts[(i + 1) % len(pts)][0], pts[i][0],
             math.hypot(pts[i][0][0] - pts[(i + 1) % len(pts)][0][0],
                        pts[i][0][1] - pts[(i + 1) % len(pts)][0][1]))
            for i in range(len(pts))]


def inside(p, ring):
    x, y = p
    hit = False
    n = len(ring)
    for i in range(n):
        x0, y0 = ring[i]
        x1, y1 = ring[(i + 1) % n]
        if (y0 > y) != (y1 > y):
            at = x0 + (y - y0) * (x1 - x0) / (y1 - y0)
            if at > x:
                hit = not hit
    return hit


def shared_segments(a, b, nd=2):
    """Axis-aligned stretches the two rings have in common, as (p, q, len)."""
    def axis_edges(q):
        out = []
        pts = ring_keys(q, nd)
        for i in range(len(pts)):
            p, r = pts[i][0], pts[(i + 1) % len(pts)][0]
            out.append((p, r))
        return out

    def axis_edges2(q):
        out = []
        pts = [key(p, nd) for p in q]
        pts = [k for k, _ in ring_keys(q, nd)]
        for i in range(len(pts)):
            out.append((pts[i], pts[(i + 1) % len(pts)]))
        return out

    segs = []
    for p1, p2 in axis_edges2(a):
        for q1, q2 in axis_edges2(b):
            if abs(p1[0] - p2[0]) < 1e-6 and abs(q1[0] - q2[0]) < 1e-6:
                if abs(p1[0] - q1[0]) > 1e-6:
                    continue
                lo = max(min(p1[1], p2[1]), min(q1[1], q2[1]))
                hi = min(max(p1[1], p2[1]), max(q1[1], q2[1]))
                if hi - lo > 1e-6:
                    segs.append(((p1[0], lo), (p1[0], hi), hi - lo))
            elif abs(p1[1] - p2[1]) < 1e-6 and abs(q1[1] - q2[1]) < 1e-6:
                if abs(p1[1] - q1[1]) > 1e-6:
                    continue
                lo = max(min(p1[0], p2[0]), min(q1[0], q2[0]))
                hi = min(max(p1[0], p2[0]), max(q1[0], q2[0]))
                if hi - lo > 1e-6:
                    segs.append(((lo, p1[1]), (hi, p1[1]), hi - lo))
    return segs


def main():
    cells = [np.array(q, dtype=float) for q in reference_cells()]
    cells.sort(key=lambda q: (round(float(q[:, 1].min()), 1),
                              round(float(q[:, 0].min()), 1)))
    print("reference cells: %d" % len(cells))
    for i, q in enumerate(cells):
        print("  %2d  u %7.2f..%7.2f  v %6.2f..%6.2f  verts %2d  area %7.1f"
              % (i, q[:, 0].min(), q[:, 0].max(), q[:, 1].min(), q[:, 1].max(),
                 len(ring_keys(q)), area(q)))

    surf, (outer, holes, _frame) = face_loops(288)
    centres = [np.array([0.5 * (h[:, 0].min() + h[:, 0].max()),
                         0.5 * (h[:, 1].min() + h[:, 1].max())]) for h in holes]

    rows = []
    for i, j in itertools.combinations(range(len(cells)), 2):
        segs = shared_segments(cells[i], cells[j])
        if not segs:
            continue
        shared = sum(s[2] for s in segs)
        union = cc._ring_union(cells[i].copy(), cells[j].copy())
        closes = union is not None
        seals = closes and any(inside(c, union) for c in centres)
        a_edges = {(p, r) for p, r, _ in edges_of(cells[i])}
        b_edges = {(p, r) for p, r, _ in edges_of(cells[j])}
        whole = all(((p, r) in a_edges or (r, p) in a_edges) and
                    ((p, r) in b_edges or (r, p) in b_edges)
                    for p, r, _ in segs)
        rows.append((i, j, shared, len(segs), closes, seals, whole,
                     len(ring_keys(cells[i])) + len(ring_keys(cells[j]))))

    print("\n%-8s %8s %6s %7s %6s %8s %8s"
          % ("pair", "shared", "segs", "closes", "seals", "wholeEdge", "vsum"))
    for i, j, shared, nsegs, closes, seals, whole, vsum in rows:
        print("(%2d,%2d)  %8.2f %6d %7s %6s %8s %8d"
              % (i, j, shared, nsegs, closes, seals, whole, vsum))

    blocked = [r for r in rows if r[5] or not r[4]]
    open_ = [r for r in rows if r[4] and not r[5]]
    print("\nadjacent pairs %d   blocked %d   still mergeable %d"
          % (len(rows), len(blocked), len(open_)))
    print("mergeable & whole-edge on both sides: %d"
          % sum(1 for r in open_ if r[6]))
    print("mergeable & NOT whole-edge        : %d"
          % sum(1 for r in open_ if not r[6]))
    print("blocked   & whole-edge            : %d"
          % sum(1 for r in blocked if r[6]))
    print("blocked   & NOT whole-edge        : %d"
          % sum(1 for r in blocked if not r[6]))


if __name__ == "__main__":
    main()
