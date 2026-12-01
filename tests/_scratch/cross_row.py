"""A row cuts a piece only when an opening straddles the row.

Face 42's reference has three rows, and each of them appears in a few stretches
only: 51.6 in five (105.25-115.75, 125.25-126, 184-185.75, 195.25-205.75,
215.25-225.75), 56.34 in one at the far right, 46.85 almost everywhere.  The
pieces between those stretches hold openings too, but no opening *crosses* the
row there -- so the row has nothing to do, and a paver that cuts on demand
leaves that piece alone.

That is the same sentence as `row_spans`, read on the piece instead of on the
band table: the row goes where an opening straddles it.  So this variant keeps
`_apply` for verticals and asks, for a row, whether the piece has such an
opening.  Nothing is matched to a reference line: the test is geometric.

    python tests/_scratch/cross_row.py            # all three faces, 288 order
    python tests/_scratch/cross_row.py rows       # rows first, then verticals
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import other_faces as O  # noqa: E402
from forgebridge import paving  # noqa: E402

import arc_recursion as ar  # noqa: E402

LEVEL = {288: 0.0, 42: 2.5, 155: 15.0}
WANT = {288: 18, 42: 30, 155: 14}


def reference(index):
    """The face's rings plus the reference cell boxes in the same uv frame."""
    region = ar.load(index)
    ux, vy = O.axes(index)
    cells = O.keep_largest(
        O.to_uv(O.ref_cells(LEVEL[index]), region,
                1.0 if ux > 0 else -1.0, 1.0 if vy < 0 else -1.0))
    lines = O.cut_lines(cells, region)
    cols = O.clusters([p for a, p, _ in lines if a == "V"])
    rows_ = O.clusters([p for a, p, _ in lines if a == "H"])
    return region, cells, cols, rows_


def apply_cross(regions, position, axis):
    """Cut the pieces an opening straddles the line in; leave the rest."""
    cut = 0
    for k in range(len(regions) - 1, -1, -1):
        region = regions[k]
        if len(region) <= 1:
            continue
        straddle = False
        for o in paving.openings(region):
            lo, hi = ((o["u0"], o["u1"]) if axis == "V" else (o["v0"], o["v1"]))
            if lo + 1e-9 < position < hi - 1e-9:
                straddle = True
                break
        if not straddle:
            continue
        left, right = paving.split(region, position, axis)
        if not left or not right:
            continue
        regions.pop(k)
        regions.extend(paving.pieces(left))
        regions.extend(paving.pieces(right))
        cut += 1
    return cut


def run(index, mode="288"):
    region, cells, cols, rows_ = reference(index)
    theirs = set(paving.boxes([[{"pts": q}] for q in cells]))
    regions = [region]
    if mode == "rows":
        seq = [(v, "H") for v in sorted(rows_, reverse=True)] + [(u, "V") for u in cols]
    else:
        seq = [(p, a) for p, a, _ in paving.plan(rows_, cols)]
    log = []
    for position, axis in seq:
        n = apply_cross(regions, position, axis) if axis == "H" else paving._apply(regions, position, axis)
        log.append((axis, position, n))
    mine = set(paving.boxes(regions))
    return regions, log, mine, theirs


def main():
    mode = "rows" if "rows" in sys.argv else "288"
    for index in (288, 42, 155):
        regions, log, mine, theirs = run(index, mode)
        print("face %3d  %-4s  %3d cells (want %2d)  shared %2d/%2d  extra %2d"
              % (index, mode, len(regions), WANT[index], len(mine & theirs), len(theirs),
                 len(mine - theirs)))
        print("      " + "  ".join("%s%.2f/%d" % (a, p, n) for a, p, n in log))


if __name__ == "__main__":
    main()
