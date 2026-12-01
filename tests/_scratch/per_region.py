"""Does a cut reach the whole face, or only the piece it was chosen for?

Face 42 (46 openings, 32 cells) says the second.  Its reference has verticals
that live in one band only -- `u = 5.75` runs from 46.85 to the top and not one
millimetre below it -- while `decompose` applies every cut to every piece that it
crosses, so the same lines give 58 cells instead of 32.

This tries the other reading, which is also how a recursive paver works: a cut
is applied to *one* piece, the piece that holds the opening which asked for it.
Rows still go across the face (nothing owns them), then each vertical is applied
to the piece that holds its own opening.

    python tests/_scratch/per_region.py            # face 42
    python tests/_scratch/per_region.py 288        # the same, on the face it fits
"""
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")
import arc_recursion as ar  # noqa: E402
import other_faces as O  # noqa: E402
from forgebridge import paving  # noqa: E402

LEVEL = {288: 0.0, 42: 2.5, 155: 15.0}
WANT = {288: 18, 42: 32, 155: 20}


def reference(index):
    region = ar.load(index)
    ux, vy = O.axes(index)
    cells = O.to_uv(O.ref_cells(LEVEL[index]), region,
                    1.0 if ux > 0 else -1.0, 1.0 if vy < 0 else -1.0)
    vert, horz = O.seams(cells)
    return region, cells, vert, horz


def owner(region, u):
    """The box of the ring whose u edge midpoint is ``u`` -- §64.1 says one."""
    for ring in region:
        p = ring["pts"]
        if abs(0.5 * (float(p[:, 0].min()) + float(p[:, 0].max())) - u) < 0.06:
            return (round(float(p[:, 0].min()), 4), round(float(p[:, 0].max()), 4),
                    round(float(p[:, 1].min()), 4), round(float(p[:, 1].max()), 4))
    return None


def cut_one(regions, position, axis, key):
    """Split only the piece that carries ring ``key``."""
    for k, region in enumerate(regions):
        here = [(round(float(r["pts"][:, 0].min()), 4), round(float(r["pts"][:, 0].max()), 4),
                 round(float(r["pts"][:, 1].min()), 4), round(float(r["pts"][:, 1].max()), 4))
                for r in region]
        if key not in here:
            continue
        left, right = paving.split(region, position, axis)
        if not left or not right:
            return 0
        regions.pop(k)
        regions[k:k] = [left, right]
        return 1
    return 0


def run(index, row_order=None):
    region, cells, vert, horz = reference(index)
    cols = O.clusters([v[0] for v in vert])
    rows_ = O.clusters([h[0] for h in horz])
    regions = [region]
    if row_order == "down":
        order = sorted(rows_, reverse=True)
    elif row_order == "up":
        order = sorted(rows_)
    else:
        order = sorted(rows_, reverse=True)
    for v in order:
        paving._apply(regions, v, "H")
    stuck = 0
    for u in cols:
        key = owner(region, u)
        if key is None:
            stuck += 1
            continue
        cut_one(regions, u, "V", key)
    want = set(paving.boxes([[{"pts": q}] for q in cells]))
    mine = set(paving.boxes(regions))
    return len(regions), len(want), len(mine & want), len(mine - want), stuck


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    index = int(args[0]) if args else 42
    print("face %d: want %d cells" % (index, WANT[index]))
    for order in ("down", "up"):
        n, want, same, extra, stuck = run(index, order)
        print("  rows %-4s then one piece per vertical: %3d cells  boxes %2d/%2d"
              "  extra %2d  unowned %d"
              % (order, n, same, want, extra, stuck))


if __name__ == "__main__":
    main()
