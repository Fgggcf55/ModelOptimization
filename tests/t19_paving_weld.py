"""T19 - a line that grazes a hole leaves one cell, not a cell plus a sliver.

Face 42's row at 56.34 passes a hundredth of a millimetre below the apex of a
round opening, so `split` cuts the material into two pieces whose boundaries
both double back, but at two different points: the two ends of the chord the
row cuts off.  A hundredth of a millimetre is below what the geometry is good
for, and MoI walks round the apex and keeps going, so the reference has one cell
there.

`_weld` therefore calls two doubling points the same pinch when they are within
`PINCH_NEAR` (0.25 mm), not only when they coincide to six decimals.  This test
pins both halves of that sentence: 0.1 welds, 0.4 does not, and a pair of
ordinary 90-degree corners never welds at all.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "app"))

import fblib as fb                      # noqa: E402
from forgebridge import paving          # noqa: E402

S = fb.Suite("t19", "相切处的两个折返点是一个夹点")


def bladed(x, top=1.0, foot=0.85):
    """A 1-wide strip whose right edge runs up, back to ``foot``, and up again.

    The ring visits the top of the blade twice, so the boundary doubles back at
    (x, top): that piece has no width across the vertex.
    """
    q = np.array([[x - 1.0, 0.0], [x, 0.0], [x, top], [x, foot], [x, top],
                  [x - 1.0, top]], float)
    return [{"pts": q}]


def mate(x, top=1.0, foot=0.85):
    """The mirror: body to the right, blade on its left edge, wound the same way."""
    q = np.array([[x, 0.0], [x + 1.0, 0.0], [x + 1.0, top], [x, top],
                  [x, foot], [x, top]], float)
    return [{"pts": q}]


def doubled_on(piece, point, tol=0.15):
    ring = paving._outer(piece)
    return any(abs(float(p[0]) - point[0]) < tol and abs(float(p[1]) - point[1]) < tol
               and paving._doubling(ring, i) >= paving.PINCH
               for i, p in enumerate(ring))


def main():
    # both pieces really do double back where the rule looks
    a = bladed(1.0)
    b = mate(1.1)
    S.check("blade.doubles", doubled_on(a, (1.0, 1.0)), True)
    S.check("mate.doubles", doubled_on(b, (1.1, 1.0)), True)

    # 0.1 apart: the same pinch within the geometry's own accuracy -> one cell
    near = [dict(p) for p in a] + [dict(p) for p in b]
    welded = paving._weld([a, b])
    S.eq("near.count", len(welded), 1)
    boxes = paving.boxes(welded)
    S.eq("near.box", [tuple(round(x, 2) for x in boxes[0])], [(0.0, 2.1, 0.0, 1.0)])
    # 1 + 1 plus the tenth-wide strip the bridge spans: that strip is the
    # material between the two doubling points, and including it is the point
    S.check("near.area", abs(abs(paving._area(welded[0][0]["pts"])) - 2.0925) < 0.01,
            abs(paving._area(welded[0][0]["pts"])))

    # 0.4 apart: two features, not one; leave them alone
    far = [dict(p) for p in a] + [dict(p) for p in mate(1.4)]
    S.eq("far.count", len(paving._weld([a, mate(1.4)])), 2)

    # ordinary corners (90 degrees) never weld, however close they are
    left = [{"pts": np.array([[0, 0], [1, 0], [1, 1], [0, 1]], float)}]
    right = [{"pts": np.array([[1, 0], [2, 0], [2, 1], [1, 1]], float)}]
    S.eq("corner.count", len(paving._weld([left, right])), 2)

    # the threshold itself: 0.2 welds, 0.3 does not
    S.eq("edge.02", len(paving._weld([a, mate(1.2)])), 1)
    S.eq("edge.03", len(paving._weld([a, mate(1.3)])), 2)
    return S.finish()


if __name__ == "__main__":
    fb.main_guard(main)
