"""T17 - a cut that lands exactly on an opening's edge.

Face 42 of the part asks for this and no face of 288 ever did: its 1.6 mm pin
bands put their midlines exactly on the bottom edges of the 9.5 mm squares, so
`46.85` is both "the mid of a pin band" and "the bottom edge of a square", and
MoI really does cut along it.

An opening whose edge lies on the cut is not split by it: the opening stays on
one side, and the side that has it wears it as a *notch* -- its ring, minus the
edge that is on the line, is spliced into the piece's outer boundary.  That is
what MoI does on face 42: the row at 46.85 exists in the gaps between the
squares and not across them.

The stitching had no rule for the "walk an edge that lies on the line" case and
could take the same chain for ever (MemoryError after two minutes on face 42).
It now walks every chain once.

The test is a plate with a square hole, cut along the hole's bottom edge.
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

S = fb.Suite("t17", "切线压在孔的边上：不挂死，两边都成立")


def rect(u0, u1, v0, v1, ccw=True):
    q = np.array([[u0, v0], [u1, v0], [u1, v1], [u0, v1]], float)
    return {"pts": q if ccw else q[::-1]}


def plate():
    """10 x 10 plate with a 4 x 4 square hole, its bottom edge on v = 3."""
    return [rect(0, 10, 0, 10), rect(3, 7, 3, 7, ccw=False)]


def area(region):
    """Signed: the outer ring is CCW and the openings are CW, so they subtract."""
    return sum(paving._area(ring["pts"]) for ring in region)


def main():
    region = plate()
    whole = area(region)
    S.check("setup.material", abs(whole - (100 - 16)) < 1e-9, whole)

    # the cut lands on the hole's bottom edge
    left, right = paving.split(region, 3.0, "H")
    S.check("on_edge.two_pieces", bool(left) and bool(right),
            "left %d rings, right %d rings" % (len(left), len(right)))
    S.check("on_edge.area_kept",
            abs(area(left) + area(right) - whole) < 1e-6,
            "%.3f + %.3f vs %.3f" % (area(left), area(right), whole))
    # the opening is on one side only, and it is a notch in that side's outer
    # ring -- 10 x 7 less the 4 x 4 square above the line
    S.eq("on_edge.above_area", round(area(left), 3), 54.0)
    S.eq("on_edge.below_area", round(area(right), 3), 30.0)
    S.eq("on_edge.rings", [len(left), len(right)], [1, 1])

    # and the plain crossing still behaves: cut through the hole's middle
    left, right = paving.split(region, 5.0, "H")
    S.check("through.two_pieces", bool(left) and bool(right), "")
    S.check("through.area_kept",
            abs(area(left) + area(right) - whole) < 1e-6,
            "%.3f + %.3f vs %.3f" % (area(left), area(right), whole))
    S.eq("through.above_area", round(area(left), 3), 42.0)
    S.eq("through.below_area", round(area(right), 3), 42.0)
    S.eq("through.rings", [len(left), len(right)], [1, 1])

    # a cut that misses the piece entirely must not split it
    # the convention: a miss gives an empty side, and the caller keeps the piece
    left, right = paving.split(region, 20.0, "H")
    S.check("miss.empty_side", not left and len(right) == 2,
            "%d / %d" % (len(left), len(right)))
    S.check("miss.whole", abs(area(right) - 84.0) < 1e-6, area(right))

    return S.finish()


if __name__ == "__main__":
    fb.main_guard(main)
