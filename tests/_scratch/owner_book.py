"""Ownership as bookkeeping, not as geometry.

The geometry tests keep failing for one reason: after a cut, an opening is no
longer the thing it was -- it is spliced into a piece's outer ring (when the cut
runs along its edge) or split into two halves (when the cut goes through it).  A
test that looks for "an opening of this piece whose mid is p" therefore stops
finding it, and a test that matches corners finds far too much, because the
corners of this face repeat: twenty-five openings share the same two v levels.

Nothing of that is needed.  Which piece an opening is in survives a cut as pure
bookkeeping: the cut is a number, the opening is a box, and the box went left,
right or both.  The rule under test is still the one the reference shows --
*the line cuts the piece its opening is in, and no other*.
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar
import other_faces as O
from forgebridge import paving

TOL = 0.06


def axis_mid(o, axis):
    if axis == "V":
        return 0.5 * (o["u0"] + o["u1"])
    return 0.5 * (o["v0"] + o["v1"])


def side_of(o, pos, axis):
    """Where an opening's box falls relative to the cut.  'L', 'R' or 'B'."""
    lo, hi = (o["u0"], o["u1"]) if axis == "V" else (o["v0"], o["v1"])
    if hi <= pos + 1e-9:
        return "L"
    if lo >= pos - 1e-9:
        return "R"
    return "B"


def decompose(region, verticals, rows_, wait=()):
    base = paving.openings(region)
    pieces = [region]
    live = [set([0]) for _ in base]          # which pieces each opening is in
    trace = []
    for position, axis, phase in paving.plan(rows_, verticals, wait):
        want = [i for i, o in enumerate(base)
                if abs(axis_mid(o, axis) - position) < TOL]
        hit = set()
        for i in want:
            hit |= live[i]

        new_pieces, remap = [], {}
        for k, piece in enumerate(pieces):
            if k in hit:
                left, right = paving.split(piece, position, axis)
                if left and right:
                    remap[k] = (len(new_pieces), len(new_pieces) + 1)
                    new_pieces.extend([left, right])
                    continue
            remap[k] = (len(new_pieces),)
            new_pieces.append(piece)
        for i, o in enumerate(base):
            side = side_of(o, position, axis)
            moved = [remap[k] for k in live[i] if k in remap]
            out = set()
            for pair in moved:
                if side == "B" and len(pair) == 2:
                    out |= set(pair)
                elif side == "L":
                    out.add(pair[0])
                elif side == "R":
                    out.add(pair[-1])
                else:
                    out |= set(pair)
            live[i] = out
        pieces = new_pieces
        trace.append((axis, position, phase, len(want), len(hit)))
    return pieces, trace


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
        got, trace = decompose(region, cols, rows_, wait)
        mine = set(paving.boxes(got))
        print("== face %d  reference %d  bookkeeping rule %d   equal %d/%d extra %d"
              % (index, want, len(got), len(mine & theirs), len(theirs),
                 len(mine - theirs)))
        if mine - theirs:
            print("   extra   %s" % sorted(mine - theirs)[:4])
        if theirs - mine:
            print("   missing %s" % sorted(theirs - mine)[:4])
        for axis, pos, phase, n_want, n_hit in trace:
            print("   %s %7.2f %s  owners %2d  pieces %2d"
                  % (axis, pos, phase, n_want, n_hit))
        print()


if __name__ == "__main__":
    main()
