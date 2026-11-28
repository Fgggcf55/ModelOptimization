"""Recover editable face outlines on each reduced CAD mesh primitive.

Index adjacency, shared boundaries, global planarity and the shading field
constrain each merge. Openings are represented by simple adjacent polygons.
"""

import heapq
import math

import numpy as np

from .topology import IndexRows, TopologyResult, _edge_data


def _cross(a, b):
    return a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]


def _plane_coordinates(points):
    local = points - points[0]
    scale = np.max(np.abs(local))
    if not np.isfinite(scale) or scale == 0:
        return None
    local = local / scale
    normal = np.cross(local, np.roll(local, -1, axis=0)).sum(axis=0)
    axis = int(np.argmax(np.abs(normal)))
    if normal[axis] == 0:
        return None
    xy = local[:, [(axis + 1) % 3, (axis + 2) % 3]].copy()
    if normal[axis] < 0:
        xy[:, 1] *= -1
    return xy


def _simple(xy):
    """Reject crossing, retraced and touching non-neighbour edges."""
    if len(np.unique(xy, axis=0)) != len(xy):
        return False
    end = np.roll(xy, -1, axis=0)
    lo, hi = np.minimum(xy, end), np.maximum(xy, end)
    for i in range(len(xy) - 2):
        j = np.arange(i + 2, len(xy) - (i == 0))
        j = j[((lo[j] <= hi[i]) & (hi[j] >= lo[i])).all(axis=1)]
        if not len(j):
            continue
        ab = end[i] - xy[i]
        cd = end[j] - xy[j]
        a, b = _cross(ab, xy[j] - xy[i]), _cross(ab, end[j] - xy[i])
        c, d = _cross(cd, xy[i] - xy[j]), _cross(cd, end[i] - xy[j])
        if np.any((a * b <= 0) & (c * d <= 0)):
            return False
    delta = end - xy
    prev = np.roll(delta, 1, axis=0)
    return not np.any(
        (_cross(prev, delta) == 0) & (np.einsum("ij,ij->i", prev, delta) <= 0)
    )


def _triangulate(points):
    """Return local corner indices, including collinear boundary vertices."""
    xy = _plane_coordinates(points)
    if xy is None:
        return None
    # A boundary that carries paving samples is mostly collinear runs, and ear
    # clipping over them cannot finish: with the points of one straight edge left
    # in the ring, every candidate ear has another sample lying on its own edge, so
    # the ear is refused as containing a vertex, and the only accepted ones are the
    # triangles of no height that the export then collapses.  So triangulate the
    # corners only and put the samples back afterwards by splitting the side they
    # sit on — exact, and every piece keeps the height of its parent.
    corners, dropped = _corners_of(xy)
    if corners is None:
        import os as _o, sys as _s
        return None
    base = _ear_clip(xy[corners])
    if base is None:
        import os as _o, sys as _s
        return None
    if not dropped:
        return np.asarray([[int(corners[i]) for i in row] for row in base], dtype=np.int64)
    pieces = []
    for row in base:
        _split_triangle(tuple(int(corners[i]) for i in row), dropped, pieces)
    import os as _o, sys as _s
    return np.asarray(pieces, dtype=np.int64)


def _corners_of(xy):
    """Ring indices that are real corners, plus the points sitting on straight edges.

    A vertex is dropped only when it lies strictly between its neighbours on one
    line; a spike (the ring doubling back on itself) turns by pi as well, but its
    dot product is negative, and removing it would change the shape.
    """
    count = len(xy)
    step = np.roll(xy, -1, axis=0) - xy
    previous = np.roll(step, 1, axis=0)
    turn = _cross(previous, step)
    scale = np.linalg.norm(previous, axis=1) * np.linalg.norm(step, axis=1)
    along = np.einsum("ij,ij->i", previous, step)
    flat = (np.abs(turn) <= 1e-9 * np.maximum(scale, 1e-30)) & (along > 0)
    if flat.all():
        return None, None
    corners = [i for i in range(count) if not flat[i]]
    if len(corners) < 3:
        return None, None
    if not flat.any():
        return corners, {}
    dropped = {}
    for position, index in enumerate(corners):
        following = corners[(position + 1) % len(corners)]
        run = []
        at = (index + 1) % count
        while at != following:
            run.append(at)
            at = (at + 1) % count
        if not run:
            continue
        span = xy[following] - xy[index]
        order = sorted(run, key=lambda q: float((xy[q] - xy[index]) @ span))
        if index < following:
            dropped[(index, following)] = order
        else:
            dropped[(following, index)] = order[::-1]
    return corners, dropped


def _split_triangle(triangle, dropped, out):
    """Cut one triangle along the sides that carry samples, keeping the winding.

    The side with the most samples is connected to the opposite corner, which is
    the only corner off that line, so every piece there has real height; the two
    remaining sides are then handled by recursion.  Splitting side by side in a
    loop would invalidate the triangle lookup as soon as one triangle owns two
    subdivided sides, and a stale lookup silently builds an inverted piece.
    """
    sides = []
    for i in range(3):
        a, b = triangle[i], triangle[(i + 1) % 3]
        run = dropped.get((a, b) if a < b else (b, a))
        if run:
            sides.append((a, b, run if a < b else run[::-1]))
    if not sides:
        out.append(triangle)
        return
    a, b, run = max(sides, key=lambda side: len(side[2]))
    other = next(c for c in triangle if c != a and c != b)
    ring = [a, *run, b]
    for p, q in zip(ring, ring[1:]):
        _split_triangle((other, p, q), dropped, out)


def _ear_clip(xy):
    """Triangulate a simple ring by ear clipping, returning local indices."""
    count = len(xy)
    if count < 3:
        return None
    step = np.roll(xy, -1, axis=0) - xy
    previous = np.roll(step, 1, axis=0)
    turns = _cross(previous, step)
    edges = np.linalg.norm(step, axis=1)
    # A cross product carries units of area, so an absolute floor is meaningless
    # here: at 8 * eps it accepted a triangle 1e-11 mm tall on a 2.5 x 7.4 mm face,
    # and the float32 export then collapsed that triangle to zero area with an
    # undecidable winding.  The convexity test is therefore a sine of the turn and
    # the ear test a triangle height.
    sine = turns / np.maximum(np.roll(edges, 1) * edges, 1e-30)
    # Stated relative to the ring, because this function is called both in
    # millimetres (the CAD stage) and in metres (the export buffers); an absolute
    # floor would mean two different things at the two call sites.  At 1e-6 of the
    # extent it sits just under what single precision can resolve, so a piece this
    # thin is below the export's resolution anyway.
    thin = 1e-6 * float(np.ptp(xy, axis=0).max())
    if np.all(sine > 1e-9):
        angles = np.arctan2(turns, np.einsum("ij,ij->i", previous, step))
        if abs(angles.sum() - 2 * math.pi) < 1e-7:
            return np.column_stack(
                (
                    np.zeros(count - 2, dtype=int),
                    np.arange(1, count - 1),
                    np.arange(2, count),
                )
            )
    if not _simple(xy):
        return None
    if count == 4:
        for start in (0, 1):
            fan = (np.array([[0, 1, 2], [0, 2, 3]]) + start) % 4
            if np.all(_signed_heights(xy[fan]) > thin):
                return fan
        return None
    live = list(range(count))
    pieces = []
    while len(live) > 3:
        ids = np.asarray(live)
        for k, current in enumerate(live):
            prev, following = live[k - 1], live[(k + 1) % len(live)]
            corners = xy[[prev, current, following]]
            # A reflex vertex, a collinear one and a sliver are all rejected here:
            # the first would produce an inverted triangle, the other two a piece
            # with no height.
            if _signed_heights(corners[None])[0] <= thin:
                continue
            a, b, c = corners
            other = xy[ids[(ids != prev) & (ids != current) & (ids != following)]]
            # A vertex sitting on the ear's own edge counts as inside: clipping it
            # anyway would lay a triangle edge straight through that vertex and
            # leave a T-junction no later stage can repair.
            inside = (
                (_cross(b - a, other - a) >= -thin * np.linalg.norm(b - a))
                & (_cross(c - b, other - b) >= -thin * np.linalg.norm(c - b))
                & (_cross(a - c, other - c) >= -thin * np.linalg.norm(a - c))
            )
            if not np.any(inside):
                pieces.append((prev, current, following))
                del live[k]
                break
        else:
            # No vertex is a clean ear any more.  Cutting the best one anyway keeps
            # the winding right and still terminates; leaving it would drop the
            # whole face over a sliver at one corner.
            heights = np.array(
                [
                    _signed_heights(xy[[live[k - 1], live[k], live[(k + 1) % len(live)]]][None])[0]
                    for k in range(len(live))
                ]
            )
            if not (heights > 0).any():
                return None
            k = int(np.argmax(heights))
            pieces.append((live[k - 1], live[k], live[(k + 1) % len(live)]))
            del live[k]
    if _signed_heights(xy[live][None])[0] <= 0:
        return None
    pieces.append(live)
    return np.asarray(pieces, dtype=np.int64)


def _signed_heights(corners):
    """Signed altitude of each triangle over its longest side.

    Ear clipping needs a test on shape, not on area: a 2 mm feature and a 200 mm
    one can produce triangles of the same area while only one is a sliver.  Height
    over the longest side is that test, and it is also what the float32 export
    cares about — a triangle thinner than the coordinate quantum loses its area and
    can flip its winding.  The sign matters just as much: an ear must turn the same
    way as the ring, so a reflex vertex has to be rejected outright.
    """
    a, b, c = corners[:, 0], corners[:, 1], corners[:, 2]
    area = _cross(b - a, c - a)
    longest = np.maximum(
        np.maximum(np.linalg.norm(b - a, axis=1), np.linalg.norm(c - b, axis=1)),
        np.linalg.norm(a - c, axis=1),
    )
    return area / np.maximum(longest, 1e-30)


def _plane_tolerance(points, normal, extent):
    """Bound round-off of CAD positions that passed through a float32 GLB.

    Also limit the allowance to a fraction of the local part dimension: a
    large world offset must never allow adjacent design planes to disappear.
    """
    magnitude = np.max(np.abs(points), axis=-2)
    ulp = np.abs(np.spacing(np.minimum(magnitude, 1e36).astype(np.float32))).astype(
        float
    )
    return (
        np.minimum(4 * np.sum(ulp * np.abs(normal), axis=-1), extent * 1e-5)
        + extent * 2e-13
    )


def _plane_edges(pos, normals, tri, directions):
    directed, _, inverse, counts = _edge_data(tri)
    order = np.argsort(inverse, kind="stable")
    both = np.flatnonzero(counts == 2)
    starts = np.cumsum(np.r_[0, counts[:-1]])[both]
    a, b = order[starts], order[starts + 1]
    eligible = (directed[a] == directed[b, ::-1]).all(axis=1)
    eligible &= np.einsum(
        "ij,ij->i", directions[a // 3], directions[b // 3]
    ) >= math.cos(math.radians(0.05))
    a, b = a[eligible], b[eligible]
    neighbours = np.full(tri.shape, -1, dtype=np.int64)
    for start in range(0, len(a), 8192):
        left, right = a[start : start + 8192], b[start : start + 8192]
        A, B = directed[left].T
        C, D = tri[left // 3, (left % 3 + 2) % 3], tri[right // 3, (right % 3 + 2) % 3]
        ids = np.column_stack((A, B, C, D))
        p = pos[ids]
        direction = directions[left // 3]
        extent = np.max(np.ptp(p, axis=1), axis=1)
        error = np.abs(np.einsum("ij,ij->i", p[:, 3] - p[:, 0], direction))
        ok = error <= _plane_tolerance(p, direction, extent)
        if normals is not None:
            # An affine normal field on a planar region remains identical
            # under a different internal triangulation (e.g. a cylinder strip).
            n = normals[ids]
            varying = np.flatnonzero(ok & np.any(n != n[:, :1], axis=(1, 2)))
            if len(varying):
                q = p[varying]
                ref = direction[varying]
                nn = n[varying]
                ab, ac, ad = (q[:, i] - q[:, 0] for i in (1, 2, 3))

                def area(x, y):
                    return np.einsum("ij,ij->i", np.cross(x, y), ref)

                den = area(ab, ac)
                u = area(ad, ac)
                v = area(ab, ad)
                residual = (
                    den[:, None] * (nn[:, 3] - nn[:, 0])
                    - u[:, None] * (nn[:, 1] - nn[:, 0])
                    - v[:, None] * (nn[:, 2] - nn[:, 0])
                )
                norm_scale = np.max(np.abs(nn), axis=(1, 2))
                ok[varying] &= np.max(
                    np.abs(residual), axis=1
                ) <= 2e-5 * norm_scale * np.minimum(abs(den), abs(v))
        left, right = left[ok], right[ok]
        neighbours.flat[left] = right // 3
        neighbours.flat[right] = left // 3
    return neighbours


def _groups(neighbours):
    joined = np.flatnonzero(neighbours.ravel() >= 0)
    if not len(joined):
        return
    a, b = joined // 3, neighbours.ravel()[joined]
    parent = np.arange(len(neighbours))
    while True:
        u, v = parent[a], parent[b]
        if np.array_equal(u, v):
            break
        np.minimum.at(parent, np.maximum(u, v), np.minimum(u, v))
        while np.any(parent[parent] != parent):
            parent = parent[parent]
    seeds = np.unique(a)
    order = seeds[np.argsort(parent[seeds], kind="stable")]
    yield from np.split(order, np.flatnonzero(np.diff(parent[order])) + 1)


def _boundaries(tri, neighbours, rows, incidence):
    """All oriented boundary loops, indexed on the original mesh."""
    region = tri[rows]
    near = neighbours[rows]
    local = np.searchsorted(rows, near)
    inside = (near >= 0) & (rows[np.minimum(local, len(rows) - 1)] == near)
    r, side = np.nonzero(~inside)
    a, b = region[r, side], region[r, (side + 1) % 3]
    vertices, uses = np.unique(region, return_counts=True)
    if (
        len(a) < 3
        or len(np.unique(a)) != len(a)
        or not np.array_equal(np.sort(a), np.sort(b))
    ):
        return [], vertices
    successor = dict(zip(a.tolist(), b.tolist()))
    loops = []
    while successor:
        start = next(iter(successor))
        loop = [start]
        vertex = successor.pop(start)
        while vertex != start:
            loop.append(vertex)
            vertex = successor.pop(vertex)
        if len(loop) < 3:
            return [], vertices
        # Cyclic order in FBX should follow the same reference vertex even
        # when source triangles arrive in a different traversal order.
        ring = np.asarray(loop, dtype=np.int64)
        loops.append(np.roll(ring, -int(np.argmin(ring))))
    interior = ~np.isin(vertices, a)
    if np.any(uses[interior] != incidence[vertices[interior]]):
        return [], vertices
    if 2 * len(vertices) - len(rows) - len(a) != 2 * (2 - len(loops)):
        return [], vertices
    return loops, vertices


def _patch_deviation(pos, normals, vertices, direction):
    # Pairwise coplanarity alone can creep around a shallow cylinder. Check
    # the ENTIRE patch against one plane and one shading field before merging.
    p = pos[vertices]
    extent = float(np.max(np.ptp(p, axis=0)))
    if extent == 0:
        return None
    d = (p - p[0]) / extent
    i = int(np.argmax(np.einsum("ij,ij->i", d, d)))
    axes = np.cross(d[i], d)
    j = int(np.argmax(np.einsum("ij,ij->i", axes, axes)))
    length = np.linalg.norm(axes[j])
    if not length:
        return None
    n = axes[j] / length
    if np.dot(n, direction) < 0:
        n = -n
    distances = (d @ n) * extent
    if np.max(np.abs(distances)) > _plane_tolerance(p, n, extent):
        return None
    # Height difference bound in source units at a matching projected point.
    deviation = float(np.ptp(distances) / np.max(np.abs(n)))
    if normals is None:
        return deviation
    shading = normals[vertices]
    if np.all(shading == shading[0]):
        return deviation
    xy = d[:, [axis for axis in range(3) if axis != int(np.argmax(abs(n)))]]
    denom = _cross(xy[i], xy[j])
    u = _cross(xy, xy[j]) / denom
    v = _cross(xy[i], xy) / denom
    estimate = (
        shading[0]
        + u[:, None] * (shading[i] - shading[0])
        + v[:, None] * (shading[j] - shading[0])
    )
    if np.max(np.abs(estimate - shading)) <= 2e-5 * np.max(np.abs(shading)):
        return deviation
    return None


def _split_connected(rows, neighbours, side):
    """Connected sets after a cut; every original triangle has one owner."""
    near = neighbours[rows]
    adj = np.searchsorted(rows, near)
    valid = (near >= 0) & (rows[np.minimum(adj, len(rows) - 1)] == near)
    adj[~valid] = -1
    adj[valid & (side[:, None] != side[np.maximum(adj, 0)])] = -1
    joined = np.any(adj >= 0, axis=1)
    pieces = [rows[group] for group in _groups(adj)]
    pieces.extend(rows[i : i + 1] for i in np.flatnonzero(~joined))
    return pieces


def _cut_candidates(pos, tri, rows, loops, normal, cad_axes=None, holes=None):
    """Cut along existing triangle edges; no boundary point ever moves.

    On a planar patch the cut is a half space, so it always spans the whole
    contour. Feed the cell lines first: the free corridors between hole boxes,
    then the box of a single opening, so the remaining slit stays short.
    """
    local_rings = []
    if cad_axes is not None:
        frame = np.asarray(cad_axes).T
        uv_all = (pos - pos[tri[rows[0], 0]]) @ frame
        used = np.unique(tri[rows])
        if loops and len(loops) > 1:
            local_rings = [uv_all[loop] for loop in loops]
        elif holes:
            # The region boundary can be non-manifold after a half-space cut,
            # so recover the openings straight from the recorded rings instead
            # of giving up on hole-aware cuts.
            local_rings = [
                uv_all[ring]
                for ring in holes
                if np.isin(ring, used).all()
            ]
    if cad_axes is not None and len(local_rings) > 1:
        # MoI wraps every opening in its own cell. Cut the free corridors
        # between neighbouring hole boxes, then the four lines of one hole's
        # box, and open the hole that is left inside that cell.
        frame = np.asarray(cad_axes).T
        uv = uv_all
        rings = local_rings
        areas = [abs(_cross(r, np.roll(r, -1, axis=0)).sum()) for r in rings]
        outer = int(np.argmax(areas))
        openings = [r for i, r in enumerate(rings) if i != outer]
        centre = uv[tri[rows]].mean(axis=1)
        boxes = [(r.min(axis=0), r.max(axis=0)) for r in openings]
        for axis in (0, 1):
            edges = np.unique(
                np.array([b[0][axis] for b in boxes] + [b[1][axis] for b in boxes])
            )
            for cut in (edges[:-1] + edges[1:]) * 0.5:
                if any(box[0][axis] < cut < box[1][axis] for box in boxes):
                    continue
                side = centre[:, axis] >= cut
                if side.any() and not side.all():
                    yield side
        for box in boxes:
            for axis in (0, 1):
                for cut in box[axis]:
                    # A line through another opening would slice that ring into
                    # two arcs; the opening would vanish from every later test
                    # and the surrounding face would be accepted too early.
                    if any(other is not box and other[0][axis] < cut < other[1][axis]
                           for other in boxes):
                        continue
                    side = centre[:, axis] >= cut
                    if side.any() and not side.all():
                        yield side
        if len(openings) == 1:
            # Only a face that already owns a single opening may open its slit.
            for ring in openings:
                for axis in (0, 1):
                    cut = (ring[:, axis].min() + ring[:, axis].max()) * 0.5
                    side = centre[:, axis] >= cut
                    if side.any() and not side.all():
                        yield side
    axes = [i for i in range(3) if i != int(np.argmax(abs(normal)))]
    xyz = pos[tri[rows]]
    xy = (xyz - xyz[0, 0]).mean(axis=1)[:, axes]
    midpoint = np.median(xy, axis=0)
    holes = []
    if len(loops) > 1:
        rings = [(pos[ring] - xyz[0, 0])[:, axes] for ring in loops]
        areas = [abs(_cross(p, np.roll(p, -1, axis=0)).sum()) for p in rings]
        outer = int(np.argmax(areas))
        holes = [
            (p.min(axis=0) + p.max(axis=0)) * 0.5
            for i, p in enumerate(rings)
            if i != outer
        ]
        midpoint = np.mean(holes, axis=0)
    vectors = []
    if len(holes) > 1:
        centered = np.asarray(holes) - midpoint
        line = np.linalg.eigh(centered.T @ centered)[1][:, -1]
        vectors.append(np.array([-line[1], line[0]]))
    spans = np.ptp(xy, axis=0)
    for axis in np.argsort(-spans, kind="stable"):
        vectors.append(np.eye(2)[axis])
    if holes:
        vectors.extend((np.array([1.0, 1.0]), np.array([1.0, -1.0])))
    seen = set()
    for v in vectors:
        side = (xy - midpoint) @ v >= 0
        if not side.any() or side.all():
            continue
        key = np.packbits(side).tobytes()
        if key not in seen:
            seen.add(key)
            yield side
    # A cut through a hole can miss all centroids on a very asymmetric part.
    order = np.argsort(xy[:, np.argmax(spans)], kind="stable")
    side = np.zeros(len(rows), dtype=bool)
    side[order[: len(rows) // 2]] = True
    if np.packbits(side).tobytes() not in seen:
        yield side


def _patch(pos, normals, tri, neighbours, rows, incidence, direction):
    loops, vertices = _boundaries(tri, neighbours, rows, incidence)
    deviation = (
        _patch_deviation(pos, normals, vertices, direction) if len(loops) == 1 else None
    )
    if deviation is not None:
        ring = loops[0]
        raster = _triangulate(pos[ring])
        if raster is not None:
            if len(ring) == 4 and raster[0, 0] == 1:
                ring = np.roll(ring, -1)
            return (ring, raster, deviation), loops
    return None, loops


def _holes_inside(part, holes, tri):
    """Openings this part still carries; a hole is inside when its ring survives.

    ``part`` holds triangle row numbers, while a hole ring lists vertex numbers,
    so the comparison has to go through the triangles the part actually uses.
    """
    if not holes:
        return 0
    used = np.unique(tri[part])
    return sum(1 for ring in holes if np.isin(ring, used).all())


def _partition(
    pos, normals, tri, neighbours, rows, incidence, directions, cad_axes=None, holes=None
):
    pending = [(np.sort(rows), None)]
    while pending:
        group, known = pending.pop()
        if len(group) < 2:
            continue
        patch, loops = (
            known
            if known is not None
            else _patch(
                pos, normals, tri, neighbours, group, incidence, directions[group[0]]
            )
        )
        closing = patch
        if patch is not None and _holes_inside(group, holes, tri) > 1:
            # One editable face may not carry two openings: keep cutting until
            # every hole sits in its own cell.
            patch = None
        if patch is not None:
            yield group, *patch
            continue
        best = None
        for side in _cut_candidates(
            pos, tri, group, loops, directions[group[0]], cad_axes, holes
        ):
            parts = _split_connected(group, neighbours, side)
            if len(parts) < 2:
                continue
            tested = []
            for part in parts:
                part = np.sort(part)
                check = (
                    (None, [])
                    if len(part) == 1
                    else _patch(
                        pos,
                        normals,
                        tri,
                        neighbours,
                        part,
                        incidence,
                        directions[part[0]],
                    )
                )
                if check[0] is not None and _holes_inside(part, holes, tri) > 1:
                    check = (None, check[1])
                tested.append((part, check))
            unresolved = [
                len(p) for p, (result, _) in tested if len(p) > 1 and result is None
            ]
            score = (
                len(parts) + len(unresolved),
                sum(unresolved),
                max(map(len, parts)),
            )
            if best is None or score < best[0]:
                best = score, tested
            if len(parts) == 2 and not unresolved:
                break
        if best is not None:
            pending.extend(reversed(best[1]))
        elif closing is not None:
            # No cut separates the openings any further; a closed outline beats
            # leaving the triangles unmerged.
            yield group, *closing


def _bridge_loops(outer, hole, uv):
    """Sew a hole ring into its outer ring with the shortest double edge."""
    a = uv[np.asarray(outer, dtype=np.int64)]
    b = uv[np.asarray(hole, dtype=np.int64)]
    d = ((a[:, None, :] - b[None, :, :]) ** 2).sum(-1)
    i, j = np.unravel_index(int(np.argmin(d)), d.shape)
    outer = np.asarray(outer, dtype=np.int64)
    hole = np.asarray(hole, dtype=np.int64)
    seam = [int(outer[i])]
    seam.extend(hole[j:].tolist())
    seam.extend(hole[:j].tolist())
    seam.append(int(hole[j]))
    seam.extend(outer[i + 1:].tolist())
    seam.extend(outer[:i].tolist())
    return np.asarray(seam, dtype=np.int64)


def _voronoi_pieces(pos, normals, tri, neighbours, rows, incidence, direction,
                    cad_axes, hole_rings):
    """Grow one cell per opening, exactly one, before any face is emitted.

    MoI never lets a face carry two openings and never cuts a ring in half.
    Region growth from the rings keeps every ring whole by construction, which
    a half-space cut cannot promise on a narrow web between two openings.
    """
    frame = np.asarray(cad_axes, dtype=float).T
    uv = (pos - pos[0]) @ frame
    used = np.unique(tri[rows])
    rings = [np.asarray(r) for r in hole_rings if np.isin(r, used).all()]
    if len(rings) < 2:
        return None
    import collections

    order = np.argsort(rows)
    sorted_rows = rows[order]

    def local(index):
        j = int(np.searchsorted(sorted_rows, index))
        return j if j < len(sorted_rows) and sorted_rows[j] == index else -1

    # Multi-source region growth from the rings: every cell stays connected,
    # which a nearest-centre assignment cannot promise on an irregular mesh.
    owner = np.full(len(rows), -1, dtype=np.int64)
    queue = collections.deque()
    for k, ring in enumerate(rings):
        seeds = np.flatnonzero(np.isin(tri[rows], ring).any(axis=1))
        for s in seeds:
            if owner[s] < 0:
                owner[s] = k
                queue.append(int(s))
    while queue:
        i = queue.popleft()
        for nb in neighbours[rows[i]]:
            if nb < 0:
                continue
            j = local(int(nb))
            if j >= 0 and owner[j] < 0:
                owner[j] = owner[i]
                queue.append(j)
    owner[owner < 0] = 0
    out = []
    for k, ring in enumerate(rings):
        part = rows[owner == k]
        if len(part) < 2:
            continue
        loops, vertices = _boundaries(tri, neighbours, np.sort(part), incidence)
        if not loops:
            continue
        deviation = _patch_deviation(pos, normals, vertices, direction)
        if deviation is None:
            continue
        areas = [abs(_cross(uv[l], np.roll(uv[l], -1, axis=0)).sum()) for l in loops]
        order = int(np.argmax(areas))
        merged = loops[order]
        ok = True
        for i, loop in enumerate(loops):
            if i == order:
                continue
            merged = _bridge_loops(merged, loop, uv)
            if len(np.unique(merged)) != len(merged) - 1:
                ok = False
                break
        if not ok:
            continue
        raster = _triangulate(pos[merged])
        if raster is None:
            continue
        if len(merged) == 4 and raster[0, 0] == 1:
            merged = np.roll(merged, -1)
        out.append((np.sort(part), merged, raster, deviation))
    # A partial cell set would leave the rest as raw triangles; only take this
    # route when every opening gets a clean cell.
    if len(out) != len(rings) - 1:
        return None
    return out or None


def _pieces(
    pos, normals, tri, neighbours, rows, incidence, directions, cad_axes=None, holes=None
):
    """Remove residual cuts if two adjacent pieces form one editable face."""
    rows = np.sort(rows)
    cuts = list(
        _partition(
            pos, normals, tri, neighbours, rows, incidence, directions, cad_axes, holes
        )
    )
    # A split into two certified pieces came from an unsuccessful whole-patch
    # test; re-testing their union would give exactly the same answer.
    single_count = len(rows) - sum(len(part[0]) for part in cuts)
    if len(cuts) + single_count <= 2:
        yield from cuts
        return
    if cad_axes is not None:
        # A banded plane already follows MoI's cell outline; merging neighbours
        # back would weld every opening into one keyhole face again.
        yield from cuts
        return
    owner = np.full(len(rows), -1, dtype=np.int64)
    parts = {}
    for piece in cuts:
        part = piece[0]
        index = int(part[0])
        parts[index] = piece
        owner[np.searchsorted(rows, part)] = index
    for k in np.flatnonzero(owner < 0):
        i = int(rows[k])
        owner[k] = i
        parts[i] = (rows[k : k + 1], None, None, 0.0)
    near = neighbours[rows]
    right = np.searchsorted(rows, near)
    ok = (near >= 0) & (rows[np.minimum(right, len(rows) - 1)] == near)
    a, b = np.nonzero(ok & (rows[:, None] < near))
    edges = np.sort(np.column_stack((owner[a], owner[right[a, b]])), axis=1)
    pairs, counts = np.unique(
        edges[edges[:, 0] != edges[:, 1]], axis=0, return_counts=True
    )
    adj = {i: {} for i in parts}
    queue = []

    def link(i, j, shared):
        adj[i][j] = adj[j][i] = shared
        heapq.heappush(queue, (-shared, min(i, j), max(i, j)))

    for (i, j), count in zip(pairs, counts):
        link(int(i), int(j), int(count))
    fresh = int(rows[-1]) + 1
    while queue:
        _, i, j = heapq.heappop(queue)
        if i not in adj or j not in adj:
            continue
        group = np.sort(np.concatenate((parts[i][0], parts[j][0])))
        merged, _ = _patch(
            pos, normals, tri, neighbours, group, incidence, directions[group[0]]
        )
        if merged is None:
            continue
        index = fresh
        fresh += 1
        linked = {}
        for old in (i, j):
            del parts[old]
            for neighbour, count in adj[old].items():
                if neighbour not in (i, j):
                    linked[neighbour] = linked.get(neighbour, 0) + count
                    del adj[neighbour][old]
            del adj[old]
        adj[index] = {}
        parts[index] = (group, *merged)
        for neighbour, count in linked.items():
            link(index, neighbour, count)
    for part in sorted(parts.values(), key=lambda p: p[0][0]):
        if len(part[0]) > 1:
            yield part


def _isolated_quads(pos, tri, directions, neighbours, owner, rings):
    """An isolated two-triangle patch can retain its original drawing diagonal.

    Both triangles already passed the plane and normal-field checks together.
    Keeping the original shared diagonal as corners 0 and 2 also handles a
    concave quad. There are no interior vertices to remove in this case.
    """
    degree = np.sum(neighbours >= 0, axis=1)
    left, side = np.nonzero((degree[:, None] == 1) & (neighbours >= 0))
    right = neighbours[left, side]
    pairs = (left < right) & (degree[right] == 1)
    left, side, right = left[pairs], side[pairs], right[pairs]
    if not len(left):
        return 0.0
    opposite = np.argmax(neighbours[right] == left[:, None], axis=1)
    a = tri[left, side]
    b = tri[left, (side + 1) % 3]
    c = tri[left, (side + 2) % 3]
    d = tri[right, (opposite + 2) % 3]
    # Same winding, four distinct corners, and two positive projected areas.
    axis = np.argmax(np.abs(directions[left]), axis=1)
    sample = np.arange(len(left))
    across, toward_d = pos[b] - pos[a], pos[d] - pos[a]
    first = np.cross(toward_d, across)[sample, axis]
    second = np.cross(across, pos[c] - pos[a])[sample, axis]
    valid = (c != d) & (first * np.sign(second) > 0)
    if not np.any(valid):
        return 0.0
    quads = np.column_stack((a[valid], d[valid], b[valid], c[valid]))
    left, right = left[valid], right[valid]
    owner[right] = left
    rings.update(zip(left.tolist(), quads))
    neighbours[left] = -1
    neighbours[right] = -1
    # Keeping the source diagonal reproduces the source facets exactly.
    # Bound a consumer choosing the other diagonal in the same face as well.
    normals = directions[left]
    heights = np.abs(np.einsum("ij,ij->i", toward_d[valid], normals))
    return float(np.max(heights / np.max(np.abs(normals), axis=1)))


def merge(pos, normals, tri, directions, metrics, cad_axes=None):
    neighbours = _plane_edges(pos, normals, tri, directions)
    owner = np.arange(len(tri))
    incidence = np.bincount(tri.ravel(), minlength=len(pos))
    rings = {}
    corners_by_face = {}
    metrics["surface_rounding_bound"] = max(
        metrics["surface_rounding_bound"],
        _isolated_quads(pos, tri, directions, neighbours, owner, rings),
    )

    def accept(rows, ring, raster):
        seed = int(np.min(rows))
        owner[rows] = seed
        rings[seed] = ring
        if len(ring) > 4:
            corners_by_face[seed] = raster

    hole_rings = []
    if cad_axes is not None:
        loops, _ = _boundaries(tri, neighbours, np.arange(len(tri)), incidence)
        if len(loops) > 1:
            frame = np.asarray(cad_axes, dtype=float).reshape(2, 3)
            shape = [
                abs(_cross(r, np.roll(r, -1, axis=0)).sum())
                for r in (pos[loop] @ frame.T for loop in loops)
            ]
            outer = int(np.argmax(shape))
            hole_rings = [
                np.asarray(loop, dtype=np.int64)
                for i, loop in enumerate(loops)
                if i != outer
            ]
    for rows in _groups(neighbours):
        if cad_axes is not None and len(hole_rings) > 50:
            cells = _voronoi_pieces(
                pos, normals, tri, neighbours, rows, incidence,
                directions[rows[0]], cad_axes, hole_rings
            )
            if cells is not None:
                for cell in cells:
                    accept(cell[0], cell[1], cell[2])
                    metrics["surface_rounding_bound"] = max(
                        metrics["surface_rounding_bound"], cell[3]
                    )
                continue
        for piece, ring, raster, deviation in _pieces(
            pos, normals, tri, neighbours, rows, incidence, directions, cad_axes, hole_rings
        ):
            accept(piece, ring, raster)
            metrics["surface_rounding_bound"] = max(
                metrics["surface_rounding_bound"], deviation
            )

    roots, num_sources = np.unique(owner, return_counts=True)
    sizes = np.full(len(roots), 3, dtype=np.int64)
    for seed, ring in rings.items():
        sizes[np.searchsorted(roots, seed)] = len(ring)
    offsets = np.r_[0, np.cumsum(sizes)]
    corners = np.empty(offsets[-1], dtype=np.int64)
    single = num_sources == 1
    corners[offsets[:-1][single, None] + np.arange(3)] = tri[roots[single]]
    local_rasters = {}
    for seed, ring in rings.items():
        face = int(np.searchsorted(roots, seed))
        corners[offsets[face] : offsets[face + 1]] = ring
        if seed in corners_by_face:
            local_rasters[face] = corners_by_face[seed]
    used, remap = np.unique(corners, return_inverse=True)
    sources = IndexRows(
        np.argsort(owner, kind="stable"), np.r_[0, np.cumsum(num_sources)]
    )
    metrics.update(
        planarity_check="whole patch, float32 noise bounded by local extent",
        surface_bound_scope="projected height difference between source and output triangulation in mesh units",
        output_vertices=len(used),
        output_polygons=len(roots),
        output_triangles=int(np.sum(sizes == 3)),
        output_quads=int(np.sum(sizes == 4)),
        output_ngons=int(np.sum(sizes > 4)),
        max_polygon_sides=int(sizes.max(initial=0)),
        removed_interior_vertices=int(np.count_nonzero(incidence) - len(used)),
    )
    return TopologyResult(
        pos[used],
        normals[used] if normals is not None else None,
        IndexRows(remap, offsets),
        sources,
        metrics,
        local_rasters,
        used,
    )
