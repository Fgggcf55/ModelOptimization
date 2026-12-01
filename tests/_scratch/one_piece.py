"""A line cuts the piece that holds the opening it serves -- and no other.

Everything so far cut *every* piece a line crosses (`paving._apply`).  Face 42
says that is wrong: its reference has 30 cells where the four phases give 63.
The difference is visible in the reference itself -- six of its eighteen
verticals live only above the row at 46.85, so below that row those columns do
not exist at all.  A line that is chosen because of one opening belongs to the
piece that opening is in, and that is the only piece it cuts.

This script tests that reading on the three faces with a reference:
288 -> 18, 42 -> 30, 155 -> 14.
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


def owners_of(base, position, axis):
    """The openings this line is drawn for.

    A vertical is named by an opening's u edge midpoint (that identity holds on
    every face so far, 184 of 184 lines on 288).  A row is named by a band, so it
    serves every opening whose band centre it is.
    """
    if axis == "V":
        return {key(o) for o in base
                if abs(0.5 * (o["u0"] + o["u1"]) - position) < TOL}
    return {key(o) for o in base
            if abs(0.5 * (o["v0"] + o["v1"]) - position) < TOL}


def one_piece(region, verticals, rows_, wait=()):
    base = paving.openings(region)
    pieces = [region]
    trace = []
    for position, axis, phase in paving.plan(rows_, verticals, wait):
        want = owners_of(base, position, axis)
        cut = []
        for k in range(len(pieces) - 1, -1, -1):
            piece = pieces[k]
            if not any(key(o) in want for o in paving.openings(piece)):
                continue
            left, right = paving.split(piece, position, axis)
            if not left or not right:
                continue
            pieces.pop(k)
            pieces.extend([left, right])
            cut.append(k)
        trace.append((axis, position, phase, len(want), len(cut)))
    return pieces, trace


def run(index, level, want_cells):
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

    got, trace = one_piece(region, cols, rows_, wait)
    mine = set(paving.boxes(got))
    theirs = set(paving.boxes([[{"pts": q}] for q in cells]))
    print("== face %d  reference %d cells, one-piece rule %d"
          % (index, want_cells, len(got)))
    print("   rows %s" % " ".join("%.2f" % v for v in rows_))
    print("   wait %s" % " ".join("%.2f" % v for v in wait))
    print("   boxes equal %d / %d, extra %d, missing %d"
          % (len(mine & theirs), len(theirs), len(mine - theirs),
             len(theirs - mine)))
    if mine - theirs:
        print("   extra %s" % sorted(mine - theirs)[:5])
    if theirs - mine:
        print("   missing %s" % sorted(theirs - mine)[:5])
    for axis, pos, phase, n_want, n_cut in trace:
        print("   %s %7.2f  %s  owners %2d  pieces cut %2d"
              % (axis, pos, phase, n_want, n_cut))
    return got, theirs


def main():
    for index, level, want in ((288, 0.0, 18), (42, 2.5, 30), (155, 15.0, 14)):
        run(index, level, want)
        print()


if __name__ == "__main__":
    main()
