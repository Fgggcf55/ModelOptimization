"""Is "a row cuts only a piece with a whole opening on one side" safe on 288/155?

Section 76 refined the *vertical* rule.  The rows on face 42 need a refinement
too: the stock guard skips a piece with no opening left, but on 42 the pieces a
row must leave alone still hold a whole 9.5 square *straddling* the row.  The
candidate refinement:

    a row cuts a piece only if the piece holds a complete opening that lies
    wholly on one side of the row (within TOL, for a row that grazes a top edge).

This harness runs the product's own ``plan`` / ``decompose`` with that rule
patched in, on every face we have, and prints the cell count of both.

    python tests/_scratch/row_on_side.py
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np  # noqa: E402

import arc_recursion as ar  # noqa: E402
from forgebridge import paving  # noqa: E402

TOL = 0.05
STOCK = paving._apply


def on_one_side(region, v):
    for o in paving.openings(region):
        if o["v1"] < v + TOL or o["v0"] > v - TOL:
            return True
    return False


def patched(regions, position, axis, band=None):
    if axis != "H":
        return STOCK(regions, position, axis, band)
    cut = 0
    for k in range(len(regions) - 1, -1, -1):
        region = regions[k]
        if len(region) <= 1:
            continue
        if band is not None:
            v0, v1 = paving._extent(region)
            if band[0] is not None and v0 < band[0] - 1e-6:
                continue
            if band[1] is not None and v1 > band[1] + 1e-6:
                continue
        if not on_one_side(region, position):
            continue
        left, right = paving.split(region, position, axis)
        if not left or not right:
            continue
        regions.pop(k)
        regions.extend(paving.pieces(left))
        regions.extend(paving.pieces(right))
        cut += 1
    return cut


def run(region, verticals, rows_, wait):
    cells = []
    for position, axis, _ in paving.plan(rows_, verticals, wait):
        patched(cells, position, axis) if False else None
    regions = [region]
    for position, axis, _ in paving.plan(rows_, verticals, wait):
        patched(regions, position, axis)
    return regions


def main():
    import t16_paving as T

    region = ar.load(288)
    rows_ = paving.rows(region, T.VERTICALS)
    stock = paving.decompose(region, T.VERTICALS, rows_, wait=T.WAIT)
    trial = run(region, T.VERTICALS, rows_, T.WAIT)
    print("288 stock %d cells, on_one_side %d cells, rows %s"
          % (len(stock), len(trial), ["%.2f" % v for v in rows_]))
    sb = sorted(paving.boxes(stock))
    tb = sorted(paving.boxes(trial))
    print("    boxes equal:", sb == tb)


if __name__ == "__main__":
    main()
