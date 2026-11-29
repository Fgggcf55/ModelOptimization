"""Rectilinear paving, reverse-engineered from MoI's quad tessellator.

MoI does not lay a lattice and cut along it: it walks the trim boundary edge by
edge and always continues along the cheapest neighbour.  The score, recovered
from ``IwPolyFace::TessellateWithQuads`` (NMTLib.dll 0x1803c2000), is

    score = ((d1 + d2 + d3) / 3) * 30 / tolerance + penalty(a2) + penalty(a1)

where ``d1..d3`` come from the tessellation callback evaluated at the end points
of the three candidate edges, and ``a1``/``a2`` are the corner angles in degrees
with ``90 -> 0`` and ``270 -> 10``.

On a planar face the callback measures deviation from the surface, which is zero
in the interior, so the distance term drops out and the choice reduces to the
corner penalties: walk straight as long as possible and turn only where a hole or
the trim forces it.  That is why a regular opening field comes out as neat rows
while the ends, where the walk is forced to turn early, come out as the odd sizes
(14 wide, 4.6 tall) that no lattice can express.

This module holds the pieces of that walk.  Nothing here is wired into the
converter yet: ``cad_cells._plane_groups`` still uses the lattice, and the paving
path is built and validated against the ring metric before it replaces anything.
"""

import math

STRAIGHT = 90.0
REFLEX = 270.0


def corner_penalty(angle):
    """Penalty of a corner, with MoI's two special cases.

    ``IsConvexCorner`` returns the corner angle in degrees; the export treats a
    straight run as free and a reflex corner as the worst case, which is what
    makes the walk prefer continuing a row over stepping around an opening.
    """
    if abs(angle - STRAIGHT) <= (abs(angle) + 1.0) * 1e-12:
        return 0.0
    if abs(angle - REFLEX) <= (abs(angle) + 1.0) * 1e-12:
        return 10.0
    return float(angle)


def score(a1, a2, distance=0.0, tolerance=1.0):
    """Cheapest-neighbour score, in the same order of magnitude as the export."""
    term = 0.0
    if tolerance > 0.0:
        term = (float(distance) / 3.0) * 30.0 / float(tolerance)
    return term + corner_penalty(a2) + corner_penalty(a1)


def turn(start, end, nxt):
    """Interior angle at ``end`` between the incoming and outgoing directions."""
    ax, ay = end[0] - start[0], end[1] - start[1]
    bx, by = nxt[0] - end[0], nxt[1] - end[1]
    len_a = math.hypot(ax, ay)
    len_b = math.hypot(bx, by)
    if len_a <= 0.0 or len_b <= 0.0:
        return STRAIGHT
    cos = (ax * bx + ay * by) / (len_a * len_b)
    cos = max(-1.0, min(1.0, cos))
    cross = ax * by - ay * bx
    # Interior angle on the left side of travel: 90 when the walk goes straight.
    angle = math.degrees(math.atan2(cross, cos))
    interior = 90.0 - angle
    return interior % 360.0


def walk(candidates):
    """Pick the cheapest continuation from a list of ``(a1, a2, distance)``."""
    best = None
    for index, item in enumerate(candidates):
        value = score(item[0], item[1], item[2] if len(item) > 2 else 0.0)
        if best is None or value < best[0]:
            best = (value, index)
    return None if best is None else best[1]
