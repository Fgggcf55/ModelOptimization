"""A cut can leave one side in several pieces -- and that is not one region.

`paving.split` returns the two sides as two lists of rings.  On 288 each side
stays connected, so a side is a piece and nothing notices.  Face 42 breaks the
assumption immediately: the row at 46.85 runs in thirteen stretches, because the
pins and the squares interrupt it, so one side of that cut is a dozen separate
strips.  Handed to `openings()`, which takes the largest ring as the outer and
every other ring as a hole, that side is read as *one* piece with eleven holes --
and every later cut is then wrong.

So a side has to be split into its connected components first.  A component is an
outer ring plus the rings inside it; rings nest in this export (no ring sits
inside a hole), so one pass of containment is enough.

Everything else stays as in `two_orders.py`: a line cuts only the pieces whose
openings name it, and the order is the one `paving.plan` gives.
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np

import arc_recursion as ar
import other_faces as O
from forgebridge import paving

TOL = 0.06


def inside(ring, p):
    x, y = float(p[0]), float(p[1])
    hit = False
    n = len(ring)
    for i in range(n):
        a, b = ring[i], ring[(i + 1) % n]
        if (a[1] > y) != (b[1] > y):
            if x < a[0] + (y - a[1]) * (b[0] - a[0]) / (b[1] - a[1]):
                hit = not hit
    return hit


def components(region):
    """Split a region into pieces by ring containment."""
    rings = [r["pts"] for r in region]
    if len(rings) <= 1:
        return [region]
    areas = [abs(paving._area(r)) for r in rings]
    parent = [None] * len(rings)
    for i, r in enumerate(rings):
        probe = r[0]
        best = None
        for j, q in enumerate(rings):
            if i == j or areas[j] <= areas[i]:
                continue
            if inside(q, probe):
                if best is None or areas[j] < areas[best]:
                    best = j
        parent[i] = best
    out = []
    for i, p in enumerate(parent):
        if p is not None:
            continue
        piece = [{"pts": rings[i]}]
        for j, q in enumerate(parent):
            if q == i:
                piece.append({"pts": rings[j]})
        out.append(piece)
    # a ring whose parent is itself inside another ring still needs a home: it
    # was attached to its immediate parent, which is attached above, so the
    # loop above already grouped one level; walk up for anything left over
    seen = {id(r["pts"]) for piece in out for r in piece}
    for i, r in enumerate(rings):
        if id(r) in seen:
            continue
        out.append([{"pts": r}])
    return out


def mid(o, axis):
    return 0.5 * ((o["u0"] + o["u1"]) if axis == "V" else (o["v0"] + o["v1"]))


def which(axis, less):
    if axis == "V":
        return 0 if less else 1
    return 1 if less else 0


def side(o, pos, axis):
    lo, hi = (o["u0"], o["u1"]) if axis == "V" else (o["v0"], o["v1"])
    if hi <= pos + 1e-9:
        return "L"
    if lo >= pos - 1e-9:
        return "R"
    return "B"


def run(region, cols, rows_, wait, order, explode=True):
    base = paving.openings(region)
    pieces = components(region) if explode else [region]
    live = [{0} for _ in base]

    def apply(position, axis):
        nonlocal pieces, live
        want = {i for i, o in enumerate(base) if abs(mid(o, axis) - position) < TOL}
        target = set()
        for k, piece in enumerate(pieces):
            if not paving.openings(piece):
                continue
            if not any(k in live[i] for i in want):
                continue
            target.add(k)
        new, remap = [], {}
        for k, piece in enumerate(pieces):
            if k in target:
                left, right = paving.split(piece, position, axis)
                if left and right:
                    lparts = components(left) if explode else [left]
                    rparts = components(right) if explode else [right]
                    idx = tuple(range(len(new), len(new) + len(lparts) + len(rparts)))
                    remap[k] = (idx[:len(lparts)], idx[len(lparts):])
                    new.extend(lparts)
                    new.extend(rparts)
                    continue
            remap[k] = ((len(new),), ())
            new.append(piece)
        out = []
        for i, o in enumerate(base):
            where = side(o, position, axis)
            got = set()
            for k in live[i]:
                lefts, rights = remap[k]
                if where in ("L", "R"):
                    first = (axis == "V") == (where == "L")
                    got |= set((lefts if first else rights) or lefts)
                else:
                    got |= set(lefts) | set(rights)
            out.append(got)
        live = out
        pieces = new
        return len(target)

    log = []
    for position, axis, phase in order(cols, rows_, wait):
        log.append((axis, position, phase, apply(position, axis)))
    return pieces, log


def order_288(cols, rows_, wait):
    return paving.plan(rows_, cols, wait)


def order_rows_first(cols, rows_, wait):
    return ([(v, "H", "D") for v in sorted(rows_, reverse=True)]
            + [(u, "V", "A") for u in cols])


def setup(index, level):
    region = ar.load(index)
    ux, vy = O.axes(index)
    cells = O.keep_largest(
        O.to_uv(O.ref_cells(level), region,
                1.0 if ux > 0 else -1.0, 1.0 if vy < 0 else -1.0))
    lines = O.cut_lines(cells, region)
    cols = O.clusters([p for a, p, _ in lines if a == "V"])
    rows_ = O.clusters([p for a, p, _ in lines if a == "H"])
    outer = max(region, key=lambda r: abs(paving._area(r["pts"])))["pts"]
    v_hi = float(outer[:, 1].max())
    top = {}
    for axis, pos, spans in lines:
        if axis != "V":
            continue
        for c in cols:
            if abs(c - pos) < TOL:
                top[c] = max(top.get(c, -1e9), max(h for _, h in spans))
    wait = [c for c in cols if top.get(c, -1e9) < v_hi - TOL]
    theirs = set(paving.boxes([[{"pts": q}] for q in cells]))
    return region, cols, rows_, wait, theirs


def main():
    for index, level, want in ((288, 0.0, 18), (42, 2.5, 30), (155, 15.0, 14)):
        region, cols, rows_, wait, theirs = setup(index, level)
        for name, order in (("288-order", order_288), ("rows-first", order_rows_first)):
            for explode in (True, False):
                got, log = run(region, cols, rows_, wait, order, explode)
                mine = set(paving.boxes(got))
                print("face %3d %-10s comp=%-5s %3d cells (want %2d) eq %2d  extra %2d"
                      % (index, name, explode, len(got), want,
                         len(mine & theirs), len(mine - theirs)))
        print()


if __name__ == "__main__":
    main()
