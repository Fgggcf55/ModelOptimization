"""Ownership that survives what cutting does to an opening.

Matching a box stops working the moment a cut touches the opening: the cut
splits it in two (and the halves' boxes are not its box), or it runs along one of
its edges and the opening is spliced into the piece's outer ring.  Both happen on
face 42 within the first two cuts.

But which piece an opening is in needs no geometry at all -- the cut is a number,
the opening is a box, and the box went left, right or both.  Carried along the
same splits the pieces went through, that answers the question the reference
asks: *a vertical cuts the piece its opening is in, and no other*.

Rows are not restricted that way: on 288 the row cuts every piece that still has
an opening, which is what makes its two segments come out right.  This script
runs the two readings with the two orders (288's and rows-first).
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar
import other_faces as O
from forgebridge import paving

TOL = 0.06


def mid(o, axis):
    return 0.5 * ((o["u0"] + o["u1"]) if axis == "V" else (o["v0"] + o["v1"]))


def which(axis, where):
    """Index into `split`'s pair for the 'less than the line' half.

    `split` returns `(out[1], out[-1])`, and the sign it uses is the cross product
    with the line's *direction*: +y for a vertical cut, +x for a row.  So the
    first half is "left" of a vertical and "above" a row -- not one rule.
    """
    if axis == "V":
        return 0 if where == "L" else 1
    return 1 if where == "L" else 0


def side(o, pos, axis):
    lo, hi = (o["u0"], o["u1"]) if axis == "V" else (o["v0"], o["v1"])
    if hi <= pos + 1e-9:
        return "L"
    if lo >= pos - 1e-9:
        return "R"
    return "B"


def run(region, cols, rows_, wait, order, named_all=True):
    base = paving.openings(region)
    pieces = [region]
    live = [{0} for _ in base]

    def apply(position, axis, named_only):
        nonlocal pieces, live
        want = {i for i, o in enumerate(base) if abs(mid(o, axis) - position) < TOL}
        target = set()
        for k, piece in enumerate(pieces):
            if not paving.openings(piece):
                continue
            if named_only and not any(k in live[i] for i in want):
                continue
            target.add(k)
        new, remap = [], {}
        for k, piece in enumerate(pieces):
            if k in target:
                left, right = paving.split(piece, position, axis)
                if left and right:
                    remap[k] = (len(new), len(new) + 1)
                    new.extend([left, right])
                    continue
            remap[k] = (len(new),)
            new.append(piece)
        out = []
        for i, o in enumerate(base):
            where = side(o, position, axis)
            got = set()
            for k in live[i]:
                pair = remap[k]
                if where in ("L", "R"):
                    got.add(pair[which(axis, where)] if len(pair) == 2 else pair[0])
                elif len(pair) == 2:
                    got |= set(pair)
                else:
                    got.add(pair[0])
            out.append(got)
        live = out
        pieces = new
        return len(target)

    log = []
    for position, axis, phase in order(cols, rows_, wait):
        log.append((axis, position, phase, apply(position, axis, named_all)))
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
        for name, order, named in (("288-order", order_288, True),
                                   ("288-order-all", order_288, False),
                                   ("rows-first", order_rows_first, True)):
            got, log = run(region, cols, rows_, wait, order, named)
            mine = set(paving.boxes(got))
            print("face %3d  %-10s %2d cells (want %2d)  equal %2d/%2d  extra %2d"
                  % (index, name, len(got), want, len(mine & theirs),
                     len(theirs), len(mine - theirs)))
            print("        " + "  ".join("%s%.1f/%d" % (a, p, n) for a, p, _, n in log))
        print()


if __name__ == "__main__":
    main()
