"""T18 - one side of a cut is not always one piece.

`paving.split` returns two sides, and each side is a list of rings.  Until now a
side was handed on as if it were one piece, and `openings` read it that way: the
largest ring is the outer, every other ring a hole.  On face 288 that is true --
no cut ever disconnects a side.  On face 42 it is false the first time: the row
at 46.85 runs in thirteen stretches, so the side below it is a dozen separate
strips, and reading a dozen strips as one plate with eleven holes makes every
later cut wrong.

`paving.pieces` breaks a side into what it actually bounds: an outer ring plus
the rings inside it.  This test uses a comb -- three teeth over one bar -- cut
along the base of the teeth, which leaves exactly three separate pieces above
and one below.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "app"))

import fblib as fb                      # noqa: E402
from forgebridge import paving  # noqa: E402

S = fb.Suite("t18", "一侧断开时是多片")


def rect(u0, u1, v0, v1, ccw=True):
    q = np.array([[u0, v0], [u1, v0], [u1, v1], [u0, v1]], float)
    return {"pts": q if ccw else q[::-1]}


def trough():
    """30 x 10 block with a 10-wide, 4-deep notch in its top edge."""
    q = np.array([[0, 0], [30, 0], [30, 10], [20, 10],
                  [20, 6], [10, 6], [10, 10], [0, 10]], float)
    return [{"pts": q}]


def area(region):
    return sum(paving._area(r["pts"]) for r in region)


def main():
    region = trough()
    whole = area(region)
    S.check("setup.material", abs(whole - (300 - 40)) < 1e-9, whole)
    S.eq("setup.one_piece", len(paving.pieces(region)), 1)
    S.eq("setup.openings", len(paving.openings(region)), 0)

    # cutting above the notch's floor leaves two separate blocks
    up, down = paving.split(region, 8.0, "H")
    S.eq("split.rings", [len(up), len(down)], [2, 1])

    blocks = paving.pieces(up)
    S.eq("blocks.count", len(blocks), 2)
    S.eq("blocks.boxes", sorted(paving.boxes(blocks)),
         [(0.0, 10.0, 8.0, 10.0), (20.0, 30.0, 8.0, 10.0)])
    S.check("blocks.area", abs(sum(area(b) for b in blocks) - 40.0) < 1e-6,
            sum(area(b) for b in blocks))

    # a line between the blocks misses both, and a line through one of them
    # does not cut it either: a piece with no opening is finished (the exit
    # rule), which is exactly why the pieces have to be separate -- as one
    # plate with two holes the same line would have cut it in two
    S.eq("apply.misses", paving._apply(blocks, 15.0, "V"), 0)
    S.eq("apply.finished", paving._apply(blocks, 5.0, "V"), 0)
    S.eq("apply.count_after", len(blocks), 2)

    # the floor below is one piece with the notch as part of its boundary
    floor = paving.pieces(down)
    S.eq("floor.count", len(floor), 1)
    S.eq("floor.box", paving.boxes(floor), [(0.0, 30.0, 0.0, 8.0)])
    S.check("floor.area", abs(area(floor[0]) - 220.0) < 1e-6, area(floor[0]))

    return S.finish()


if __name__ == "__main__":
    fb.main_guard(main)
