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

What is closed, and what is not
-------------------------------
A cut is a *half plane*, not a segment: the recursion asks for a position and an
axis and the line ends wherever the piece it lands in ends.  So the length of a
cut is a consequence of when it was made, not a choice -- which is why the order
matters and why the pieces here are phases rather than a list of lines.

    phase A   every vertical that does not wait      (full height)
    phase B   the top row                            (splits the face)
    phase C   the verticals that wait                (stop at the row by construction)
    phase D   the remaining rows, top down

Three of the four inputs are derived: a line's placement is the normal at a whole
edge's midpoint (14 of 14 reference lines on face 288), a row sits at the middle
of an opening's band (the two rows of face 288, to 0.01 mm), and a row's extent
comes out of the split itself.  The fourth, which verticals wait for the row, is
*not* derivable: on face 288 the predicate "does this column still hold a closed
opening above the row" is false for all twelve, and 278 and 194.5 have the same
hole structure while only one of them waits.  ``wait`` is therefore a parameter
with an empty default: the phases are exact, the waiting set is the answer.

``decompose`` is that engine.  Nothing else in this module depends on it and it
depends on nothing but numpy, so the port into ``cad_cells`` is a call, not a
rewrite.
"""

import math

import numpy as np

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


# ------------------------------------------------------------- splitting
#
# A region is a list of rings -- the outer one need not come first, the largest
# ring is taken as the outer -- and every ring is ``{"pts": Nx2}`` in plane
# coordinates, CCW outer and CW openings.  A split returns two regions of the
# same shape, either of which may be empty when the line misses the piece.

SIDE_EPS = 1e-7      # a vertex this close to the cut line is on it


def _area(pts):
    x, y = pts[:, 0], pts[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y))


def _cross(a, b):
    return float(a[0]) * float(b[1]) - float(a[1]) * float(b[0])


def _inside(ring, p):
    """Point in ring, by ray casting; ``p`` must not sit on an edge."""
    x, y = float(p[0]), float(p[1])
    hit = False
    n = len(ring)
    for i in range(n):
        a, b = ring[i], ring[(i + 1) % n]
        if (a[1] > y) != (b[1] > y):
            if x < a[0] + (y - a[1]) * (b[0] - a[0]) / (b[1] - a[1]):
                hit = not hit
    return hit


def _probe(ring):
    """A point strictly inside the ring, off its boundary.

    The midpoint of the first edge nudged to the inner side.  A vertex or a
    centroid will not do: a ring that wraps a notch has its centroid outside it,
    and a vertex sits on the boundary, where containment is ambiguous.
    """
    a, b = ring[0], ring[1 % len(ring)]
    mid = 0.5 * (a + b)
    t = b - a
    nrm = np.array([-t[1], t[0]])
    if _area(ring) < 0.0:
        nrm = -nrm
    ln = float(np.hypot(nrm[0], nrm[1])) or 1.0
    return mid + nrm / ln * 1e-6


PINCH = 150.0        # degrees of doubling back at a vertex: a pinch, not a corner
PINCH_NEAR = 0.25    # mm; two doubling points this close are one pinch


def _outer(region):
    return max(region, key=lambda r: abs(_area(r["pts"])))["pts"]


def _doubling(ring, i):
    """Degrees between the edge into vertex ``i`` and the edge out of it.

    A straight run is 0 and a cut corner 90.  Near 180 the boundary goes out and
    comes straight back, so the piece has no width across that vertex: the two
    edges there are the two sides of a slit, not two walls of a corner.
    """
    p, v, q = ring[i - 1], ring[i], ring[(i + 1) % len(ring)]
    ax, ay = float(v[0] - p[0]), float(v[1] - p[1])
    bx, by = float(q[0] - v[0]), float(q[1] - v[1])
    la, lb = math.hypot(ax, ay), math.hypot(bx, by)
    if la <= 1e-12 or lb <= 1e-12:
        return 0.0
    return math.degrees(math.acos(max(-1.0, min(1.0, (ax * bx + ay * by) / (la * lb)))))


def _splice(r1, r2, i, j):
    """One ring walking ``r1`` from the pinch all the way round, then ``r2``.

    Both rings are closed, so the walk leaves the shared vertex along ``r1`` and
    comes back to it, then does the same for ``r2``.  The result touches itself
    at that vertex and nowhere else: the same outline with the pinch prised
    open, which is what the area sum and the outer box then read.
    """
    out = [r1[(i + k) % len(r1)] for k in range(len(r1))]
    out += [r2[(j + k) % len(r2)] for k in range(1, len(r2))]
    keep = [out[0]]
    for p in out[1:]:
        if math.hypot(float(p[0] - keep[-1][0]), float(p[1] - keep[-1][1])) > 1e-9:
            keep.append(p)
    return np.asarray(keep, dtype=float)


def _weld(groups):
    """Join pieces that a cut only pinched apart.

    A cut line that runs through an opening's widest point, or along a tangent
    of one, leaves the side below connected at a single point: face 42's row at
    46.85 is tangent to the twelve round openings (their centres sit at 51.60,
    radius 4.75), so the belt under the row at 51.60 is several strips that meet
    only at the openings' bottoms.  ``pieces`` sees separate rings because the
    join is zero wide; MoI walks one cell through it, and the reference has one
    cell there (u 100-126, u 184-226).

    The signature is the doubling back (``_doubling``): at a pinch the boundary
    goes out and comes back, at a cut corner it turns 90.  Two pieces that turn
    back at the same point are welded in place, holes and all.

    "The same point" is read with ``PINCH_NEAR``, because a line that crosses a
    circle a hundredth of a millimetre below its apex leaves two doubling points
    a tenth apart, at the two ends of the chord it cuts.  That is still one
    pinch: the walk MoI takes goes round the apex and comes back to the line.
    """
    while True:
        cand = []
        for g, piece in enumerate(groups):
            ring = _outer(piece)
            for i, p in enumerate(ring):
                if _doubling(ring, i) >= PINCH:
                    cand.append((g, i, float(p[0]), float(p[1])))
        got = None
        best = None
        for a in range(len(cand)):
            for b in range(a + 1, len(cand)):
                ga, ia, ua, va = cand[a]
                gb, ib, ub, vb = cand[b]
                if ga == gb:
                    continue
                d = max(abs(ua - ub), abs(va - vb))
                if d <= PINCH_NEAR and (best is None or d < best):
                    best = d
                    got = (ga, ia, gb, ib)
        if got is None:
            return groups
        ga, ia, gb, ib = got
        ra, rb = _outer(groups[ga]), _outer(groups[gb])
        ring = _splice(ra, rb, ia, ib)
        holes = [{"pts": r["pts"]} for r in groups[ga] + groups[gb]
                 if r["pts"] is not ra and r["pts"] is not rb]
        groups[ga] = [{"pts": ring}] + holes
        groups.pop(gb)


def pieces(region):
    """The pieces the rings of ``region`` actually bound.

    A cut can leave one side in several separate pieces, and a side that is
    three strips is not one plate with two holes: face 42's row at 46.85 runs in
    thirteen stretches, so below it there are a dozen strips.  ``openings``
    cannot tell the difference (it takes the largest ring as the outer and the
    rest as holes), so a side is broken up here before anything reads it.

    Rings nest only one level in these faces, but the walk up the parents is
    written generally: a piece is an outer ring plus every ring whose chain of
    containers ends at it.

    The split is not the last word on how many pieces there are: a cut that
    pinches a side at a tangency leaves one piece written as two, and ``_weld``
    puts those back together.
    """
    rings = [r["pts"] for r in region]
    if len(rings) <= 1:
        return [region]
    area = [abs(_area(r)) for r in rings]
    parent = []
    for i, ring in enumerate(rings):
        p = _probe(ring)
        best = -1
        for j, other in enumerate(rings):
            if j == i or area[j] <= area[i]:
                continue
            if _inside(other, p) and (best < 0 or area[j] < area[best]):
                best = j
        parent.append(best)
    groups = {}
    for i in range(len(rings)):
        k = i
        while parent[k] >= 0:
            k = parent[k]
        groups.setdefault(k, []).append(i)
    return _weld([[{"pts": rings[i]} for i in g] for g in groups.values()])


def _frame(position, axis):
    """Point and direction of a cut line."""
    if axis == "V":
        return np.array([float(position), 0.0]), np.array([0.0, 1.0])
    return np.array([0.0, float(position)]), np.array([1.0, 0.0])


def _refine(pts, m, d):
    """Insert the crossings, so every vertex is strictly off the cut line."""
    n = len(pts)
    s = [_cross(d, p - m) for p in pts]
    out = []
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        sa, sb = s[i], s[(i + 1) % n]
        out.append(a)
        if (sa > SIDE_EPS > sb) or (sa < -SIDE_EPS < sb):
            out.append(a + (sa / (sa - sb)) * (b - a))
    return np.asarray(out, dtype=float)


def _chains(pts, m, d):
    """(chains that start and end on the line, rings that lie wholly on one side).

    The on-line vertex belongs to both chains it separates: without that, the
    ring the stitching builds would close with a diagonal instead of a stretch
    of the cut.
    """
    pts = _refine(pts, m, d)
    n = len(pts)
    s = [_cross(d, p - m) for p in pts]
    on = [abs(v) <= SIDE_EPS for v in s]
    if not any(on):
        return [], [(1 if s[0] > 0 else -1, pts)]
    if all(on):
        return [], []
    start = next(i for i in range(n) if on[i])
    order = [(start + i) % n for i in range(n)]
    chains, cur = [], None
    anchor = pts[start]
    for k in order[1:] + [order[0]]:
        if on[k]:
            if cur is not None:
                cur[1].append(pts[k])
                chains.append(cur)
                cur = None
            anchor = pts[k]
            continue
        side = 1 if s[k] > 0 else -1
        if cur is None:
            cur = (side, [anchor, pts[k]])
        elif cur[0] == side:
            cur[1].append(pts[k])
        else:
            raise RuntimeError("sign flip without a crossing")
    return chains, []


def _stitch(chains, side, m, d):
    """Join one side's chains along the cut line into closed rings.

    Chains are ordered by their projection on the cut direction, not by their
    distance from the line: every chain end lies *on* the line, so that distance
    is zero for all of them.  The piece on the left of ``d`` walks with ``d``
    along its boundary, so its chain ends are visited in increasing projection
    and the right-hand piece in decreasing.
    """
    if not chains:
        return []
    runs = []
    for c in chains:
        p0 = np.asarray(c[1][0], float)
        p1 = np.asarray(c[1][-1], float)
        runs.append({"pts": c[1],
                     "s0": float(np.dot(d, p0 - m)), "s1": float(np.dot(d, p1 - m)),
                     "used": False})
    rings = []
    for seed in range(len(runs)):
        if runs[seed]["used"]:
            continue
        pts, i, closed = [], seed, False
        while True:
            r = runs[i]
            r["used"] = True
            pts.extend(r["pts"])
            end = r["s1"]
            best, gap_best = None, None
            for k, c in enumerate(runs):
                if c["used"] and k != seed:
                    continue                  # every chain is walked once
                gap = (c["s0"] - end) * side
                if k == seed and gap < -1e-6:
                    continue                  # the seed's start is behind us
                if gap < -1e-6:
                    continue
                if gap_best is None or gap < gap_best:
                    best, gap_best = k, gap
            if best is None or best == seed:
                closed = True
                break
            i = best
        if not closed:
            raise RuntimeError("open ring on side %d" % side)
        rings.append(np.asarray(pts, dtype=float))
    out = []
    for pts in rings:
        keep = [pts[0]]
        for j in range(1, len(pts)):
            if math.hypot(*(pts[j] - keep[-1])) > 1e-9:
                keep.append(pts[j])
        if len(keep) > 1 and math.hypot(*(keep[0] - keep[-1])) < 1e-9:
            keep = keep[:-1]
        out.append(np.asarray(keep, dtype=float))
    return out


def split(region, position, axis):
    """The two halves of ``region`` either side of the line, holes and all."""
    m, d = _frame(position, axis)
    out = {1: [], -1: []}
    chains = []
    for ring in region:
        mine, whole = _chains(ring["pts"], m, d)
        for side, pts in whole:
            out[side].append({"pts": pts})
        chains.extend(mine)
    for side in (1, -1):
        for pts in _stitch([c for c in chains if c[0] == side], side, m, d):
            out[side].append({"pts": pts})
    return out[1], out[-1]


def _extent(region):
    """The piece's own v range, taken from its outer ring."""
    outer = max(region, key=lambda r: abs(_area(r["pts"])))["pts"]
    return float(outer[:, 1].min()), float(outer[:, 1].max())


def _apply(regions, position, axis, band=None):
    """Cut every piece the line crosses; return how many were cut.

    A piece with no opening is finished and is not cut again -- that is MoI's
    own exit (`if (edgeCount < 5)` counts the hole rings, so a piece that still
    has one can never get there) and it is what stops the recursion from shaving
    a cell for ever.

    A side of a split is not always one piece (see ``pieces``), so the sides go
    through it: the strips a broken row leaves behind are separate pieces from
    that moment on, and the row that breaks them is not one cut in the count.

    ``band`` is ``(lo, hi)`` in v: only the pieces whose own extent lies inside
    it are cut.  A phase cannot do without it -- "a waiting vertical stops at the
    row" is not true of ``split``, which sends the line through every piece it
    crosses, so without a band a deferred vertical also shaves the band below
    the row (face 42: 10.5 cuts the big hole at 9.3-22.7 and the 11.5 row is
    left with nothing to do, 36 cells instead of 35).  MoI gets the same effect
    from the recursion, where a line is chosen *inside* one piece; a band is how
    that is said on a flat list of lines.
    """
    cut = 0
    for k in range(len(regions) - 1, -1, -1):
        region = regions[k]
        if len(region) <= 1:
            continue
        if band is not None:
            v0, v1 = _extent(region)
            if band[0] is not None and v0 < band[0] - 1e-6:
                continue
            if band[1] is not None and v1 > band[1] + 1e-6:
                continue
        left, right = split(region, position, axis)
        if not left or not right:
            continue                          # the line misses this piece
        regions.pop(k)
        regions.extend(pieces(left))
        regions.extend(pieces(right))
        cut += 1
    return cut


# ------------------------------------------------------------- the rows


def openings(region):
    """The holes of a region, as boxes: every ring other than the largest."""
    outer = max(range(len(region)), key=lambda k: abs(_area(region[k]["pts"])))
    out = []
    for i, ring in enumerate(region):
        if i == outer:
            continue
        p = ring["pts"]
        out.append({"ring": i,
                    "u0": float(p[:, 0].min()), "u1": float(p[:, 0].max()),
                    "v0": float(p[:, 1].min()), "v1": float(p[:, 1].max())})
    return out


def row_spans(boxes, verticals, v, u_lo, u_hi):
    """Where a row at depth ``v`` has to be cut.

    A vertical splits every opening whose u extent straddles it, so an opening
    that straddles none sits whole inside one gap and only a row can cut it.
    The row goes through exactly those gaps, and gaps that touch merge.  The
    gaps are bounded by the verticals that still exist at that depth, which is
    why a row above a vertical that stopped short runs straight over it.
    """
    xs = sorted([float(u_lo), float(u_hi)]
                + [float(u) for u, v0, v1 in verticals if v0 < v < v1])
    gaps = list(zip(xs, xs[1:]))
    need = []
    for o in boxes:
        if not o["v0"] < v < o["v1"]:
            continue
        for g0, g1 in gaps:
            if g0 <= o["u0"] and o["u1"] <= g1:
                need.append((g0, g1))
                break
    need.sort()
    dedup = []
    for g in need:
        if not dedup or dedup[-1] != g:
            dedup.append(g)                   # two openings, one gap, one row
    out = []
    for g0, g1 in dedup:
        if out and abs(g0 - out[-1][1]) < 1e-6:
            out[-1] = (out[-1][0], g1)
        else:
            out.append((g0, g1))
    return out


def rows(region, verticals):
    """The rows of a region: each opening's mid, kept where a row would cut.

    A row sits at the middle of an opening's band and the openings of one band
    share that middle, so the candidates collapse to one line per band.  A band
    whose middle falls where no opening sits whole -- a tall opening spanning two
    others, say -- is not a row at all: it would cut nothing, and the empty span
    says so.  Two candidates that cut the same segments are one row; the lower
    of the two is kept.
    """
    outer = max(region, key=lambda r: abs(_area(r["pts"])))["pts"]
    lo, hi = float(outer[:, 1].min()), float(outer[:, 1].max())
    u_lo, u_hi = float(outer[:, 0].min()), float(outer[:, 0].max())
    boxes = openings(region)
    full = [(u, lo, hi) for u in sorted(float(x) for x in verticals)]
    out, seen = [], set()
    for v in sorted({0.5 * (o["v0"] + o["v1"]) for o in boxes}):
        cover = tuple((round(a, 6), round(b, 6))
                      for a, b in row_spans(boxes, full, v, u_lo, u_hi))
        if not cover or cover in seen:
            continue
        seen.add(cover)
        out.append(v)
    return out


def plan(rows_, verticals, wait=()):
    """The four phases, as ``(position, axis, phase)``.

    ``wait`` holds the verticals that are applied *after* the top row.  Nothing
    in the sequence is a position and no length is chosen.

    The remark that used to stand here -- that a waiting vertical "stops at the
    row because there is nothing above it left to cut" -- is wrong: ``split``
    cuts the line through every piece it crosses, so a waiting vertical also
    lands in the band below the row.  Face 42 shows it: with 10.5 waiting, the
    bottom band still gets cut at 10.5 and the 11.5 row finds nothing to do.
    What a waiting vertical needs is a band (``_apply(..., band=...)``); on a
    single row that is ``(row, None)``, and where the row is not the lowest line
    of the face the band has two ends (spec 72.3).
    """
    wait = {float(u) for u in wait}
    rows_ = sorted(float(v) for v in rows_)
    us = sorted(float(u) for u in verticals)
    if not rows_:
        return [(u, "V", "A") for u in us if u not in wait]
    top = rows_[-1]
    out = [(u, "V", "A") for u in us if u not in wait]
    out.append((top, "H", "B"))
    out += [(u, "V", "C") for u in us if u in wait]
    out += [(v, "H", "D") for v in reversed(rows_) if v < top - 1e-9]
    return out


def decompose(region, verticals, rows_=None, wait=()):
    """Cut a face into cells with the four phases; returns the cells.

    ``verticals`` are the positions of the cut lines, ``rows_`` is derived from
    the openings when it is not given, and ``wait`` says which verticals are
    applied after the top row.  Everything else is a consequence of the order.
    """
    if rows_ is None:
        rows_ = rows(region, verticals)
    regions = [region]
    for position, axis, _ in plan(rows_, verticals, wait):
        _apply(regions, position, axis)
    return regions


def crossings(region, verticals, rows_=()):
    """Which lines of a plan pass through each opening.

    A paving is only valid if no cell ends up holding a whole opening, so every
    opening has to be crossed by some line: a vertical through its u range, or a
    row through its v range.  On face 288 the reference satisfies this without a
    single exception -- twenty-three openings, twenty-three crossings, and the
    eleven hole-centre verticals cover twenty of them exactly once between them
    (nine pairs and two singles), while the two rows take the three leftovers.
    An entry here with an empty list is an opening the plan would leave intact,
    which is the one failure ``boxes`` cannot see.
    """
    out = []
    for o in openings(region):
        hit = [("V", float(u)) for u in verticals
               if o["u0"] + 1e-9 < float(u) < o["u1"] - 1e-9]
        hit += [("H", float(v)) for v in rows_
                if o["v0"] + 1e-9 < float(v) < o["v1"] - 1e-9]
        out.append((o, hit))
    return out


def whole(region, verticals, rows_=()):
    """The openings a plan would leave inside a cell, as ``(u0, u1, v0, v1)``."""
    return [(o["u0"], o["u1"], o["v0"], o["v1"])
            for o, hit in crossings(region, verticals, rows_) if not hit]


def boxes(cells):
    """Outer box of each cell, as ``(u0, u1, v0, v1)`` rounded to 0.1 mm."""
    out = []
    for cell in cells:
        ring = max(cell, key=lambda r: abs(_area(r["pts"])))["pts"]
        out.append((round(float(ring[:, 0].min()), 1), round(float(ring[:, 0].max()), 1),
                    round(float(ring[:, 1].min()), 1), round(float(ring[:, 1].max()), 1)))
    return out
