"""Rows first, then verticals -- and a vertical only cuts a piece that names it.

Two things came out of the trace on 288.  First, the row's two segments
(164.5-222 and 234.5-344.5) are exactly the u extents of pieces 5, 7 and 8 --
the only pieces that still hold an opening when the row is applied.  So the row
is not "limited to the pieces of its band": it cuts *every* piece that still has
an opening, which is what `paving._apply` already does, and the exit rule is
what makes the row look broken.  Second, on face 42 the rows have to come first:
the reference cuts 46.85 across the whole width and then the verticals only
above it, which cannot happen in the 288 order.

So the order is not one sequence for all faces.  This script asks the smallest
question: with rows before verticals, and a vertical limited to the pieces whose
openings name it, does 42 give 30 and 155 give 14 -- while 288 keeps 18?
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar
import other_faces as O
from forgebridge import paving

TOL = 0.06


def key(o):
    return (round(o["u0"], 3), round(o["u1"], 3), round(o["v0"], 3), round(o["v1"], 3))


def cut(regions, pos, axis, named=None):
    """Cut the pieces that cross the line; with `named`, only those that hold it."""
    n = 0
    for k in range(len(regions) - 1, -1, -1):
        piece = regions[k]
        here = paving.openings(piece)
        if not here:
            continue
        if named is not None and not any(key(o) in named for o in here):
            continue
        left, right = paving.split(piece, pos, axis)
        if not left or not right:
            continue
        regions.pop(k)
        regions.extend([left, right])
        n += 1
    return n


def order_rows_first(region, cols, rows_, wait):
    base = paving.openings(region)
    regions = [region]
    bands = {v: {key(o) for o in base if abs(0.5 * (o["v0"] + o["v1"]) - v) < TOL}
             for v in rows_}
    names = {u: {key(o) for o in base if abs(0.5 * (o["u0"] + o["u1"]) - u) < TOL}
             for u in cols}
    log = []
    for v in sorted(rows_, reverse=True):
        log.append(("H", v, cut(regions, v, "H")))
    for u in cols:
        log.append(("V", u, cut(regions, u, "V", names[u])))
    return regions, log


def order_288(region, cols, rows_, wait):
    regions = [region]
    log = []
    for position, axis, phase in paving.plan(rows_, cols, wait):
        log.append((axis, position, paving._apply(regions, position, axis)))
    return regions, log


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
        for name, fn in (("rows-first", order_rows_first), ("288-order", order_288)):
            got, log = fn(region, cols, rows_, wait)
            mine = set(paving.boxes(got))
            print("face %3d  %-10s %2d cells (want %2d)  equal %2d/%2d  extra %2d"
                  % (index, name, len(got), want, len(mine & theirs),
                     len(theirs), len(mine - theirs)))
            print("        " + "  ".join("%s%.1f:%d" % (a, p, n) for a, p, n in log))
        print()


if __name__ == "__main__":
    main()
