"""Which piece does a line belong to?  A vertex-sharing test, swept.

`one_piece.py` matched an opening by its box, which dies the moment an earlier
cut splices that opening into a piece's outer ring (face 42 does exactly that:
the cut at 5.75 lies on the left edge of the opening 5.75-15.25).  Matching by
box also cannot answer the 288 question, where a vertical has to cut one piece
and not its neighbour.

The rings keep their vertices even when they are spliced together, so a cheap
and robust ownership test is *shared corners*: piece P owns opening O when at
least `need` of O's corners are corners of P.  This script sweeps `need` and the
"never cut a piece with no opening" exit, on the three faces that have a
reference.
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar
import other_faces as O
from forgebridge import paving

TOL = 0.06


def corners(pts, nd=2):
    return {(round(float(p[0]), nd), round(float(p[1]), nd)) for p in pts}


def axis_mid(o, axis):
    if axis == "V":
        return 0.5 * (o["u0"] + o["u1"])
    return 0.5 * (o["v0"] + o["v1"])


def decompose_owner(region, verticals, rows_, wait, need, exit_rule):
    base = paving.openings(region)
    base_rings = []
    for o in base:
        pass
    # every ring of the face, so an opening can be matched to its own corners
    pts_of = {}
    for i, ring in enumerate(region):
        pts_of[i] = corners(ring["pts"])

    # the opening boxes come in the same order as the non-outer rings of region
    outer = max(range(len(region)), key=lambda k: abs(paving._area(region[k]["pts"])))
    rings_of = [i for i in range(len(region)) if i != outer]
    box_of_ring = {}
    for o in base:
        for i in rings_of:
            p = region[i]["pts"]
            if (abs(float(p[:, 0].min()) - o["u0"]) < 1e-6
                    and abs(float(p[:, 0].max()) - o["u1"]) < 1e-6
                    and abs(float(p[:, 1].min()) - o["v0"]) < 1e-6
                    and abs(float(p[:, 1].max()) - o["v1"]) < 1e-6):
                box_of_ring[i] = o
                break

    pieces = [region]
    trace = []
    for position, axis, phase in paving.plan(rows_, verticals, wait):
        want = [i for i, o in box_of_ring.items()
                if abs(axis_mid(o, axis) - position) < TOL]
        cut = 0
        for k in range(len(pieces) - 1, -1, -1):
            piece = pieces[k]
            if exit_rule and len(piece) <= 1:
                continue
            have = set()
            for r in piece:
                have |= corners(r["pts"])
            if not any(len(pts_of[i] & have) >= need for i in want):
                continue
            left, right = paving.split(piece, position, axis)
            if not left or not right:
                continue
            pieces.pop(k)
            pieces.extend([left, right])
            cut += 1
        trace.append((axis, position, phase, len(want), cut))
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


FACES = ((288, 0.0, 18), (42, 2.5, 30), (155, 15.0, 14))


def main():
    data = {}
    for index, level, want in FACES:
        data[index] = (setup(index, level), want)
    print("%-8s %-6s %-6s  %s" % ("need", "exit", "288", "42 / 155"))
    for need in (1, 2, 3, 4):
        for exit_rule in (True, False):
            out = []
            for index, level, want in FACES:
                (region, cols, rows_, wait, theirs), _ = data[index]
                got, trace = decompose_owner(region, cols, rows_, wait, need, exit_rule)
                mine = set(paving.boxes(got))
                out.append("%2d cells (want %2d, eq %2d)"
                           % (len(got), want, len(mine & theirs)))
            print("%-8d %-6s  %s" % (need, "yes" if exit_rule else "no",
                                     "  |  ".join(out)))


if __name__ == "__main__":
    main()
