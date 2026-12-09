"""Conservative polygon layouts for one already-triangulated mesh primitive.

This module neither remeshes CAD surfaces nor welds positions. ``triangles``
preserves the supplied arrays. ``quads_triangles`` removes only a common edge
between two convex, exactly coplanar, adequately shaped source triangles
whose normal field is compatible with either polygon diagonal.
``ngons`` recovers simple planar outlines and leaves holes partitioned.
``quads`` splits EVERY source triangle into three quads using edge midpoints
and a centroid. Sharing midpoints by *index* makes that subdivision conforming
where the source was conforming; existing seams and defects remain distinct.

The strict all-quad layout is shape-preserving subdivision, not artist-style
retopology. It triples the face count and does not cure skinny source faces.
Added vertices use float64 arithmetic, so the reported rounding bound applies
to the input triangular surface, never to an original analytic CAD surface.
"""
from dataclasses import dataclass
from collections import Counter
from collections.abc import Sequence
import math
import operator
import os

import numpy as np

MODES = ('triangles', 'quads_triangles', 'ngons', 'quads')


class TopologyError(ValueError):
    """The requested layout cannot be produced without an unsafe change."""


@dataclass(frozen=True)
class IndexRows(Sequence):
    """Compact, variable-length integer rows without per-polygon objects."""
    indices: np.ndarray
    offsets: np.ndarray

    def __len__(self):
        return len(self.offsets) - 1

    def __getitem__(self, index):
        if isinstance(index, slice):
            return tuple(self[i] for i in range(*index.indices(len(self))))
        index = operator.index(index)
        if index < 0:
            index += len(self)
        if index < 0 or index >= len(self):
            raise IndexError(index)
        return self.indices[self.offsets[index]:self.offsets[index + 1]]

    def __iter__(self):
        for start, end in zip(self.offsets[:-1], self.offsets[1:]):
            yield self.indices[start:end]


@dataclass(frozen=True)
class TopologyResult:
    positions: np.ndarray
    normals: np.ndarray | None
    polygons: Sequence
    source_triangles: Sequence
    metrics: dict
    corner_rasters: dict | None = None
    vertex_ids: np.ndarray | None = None


def polygon_buffers(polygons, positions=None, corner_rasters=None):
    """Flatten FBX polygon corners and produce a separate filled-surface index buffer.

    The raster indices refer to corner occurrences. This also works when a
    consumer needs its own vertices at each corner for flat shading.
    """
    if isinstance(polygons, IndexRows):
        corners, offsets = polygons.indices, polygons.offsets
    else:
        if isinstance(polygons, np.ndarray):
            corners = polygons.ravel()
            offsets = np.arange(len(polygons)+1, dtype=np.int64)*polygons.shape[1]
        else:
            sizes = np.fromiter(map(len, polygons), dtype=np.int64)
            offsets = np.r_[0, np.cumsum(sizes)]
            corners = np.fromiter((v for face in polygons for v in face), dtype=np.int64)
    sizes = np.diff(offsets)
    if np.any(sizes < 3):
        raise TopologyError('a polygon requires at least three corners')
    starts = np.r_[0, np.cumsum(sizes-2)]
    raster = np.empty((starts[-1], 3), dtype=np.int64)
    for width in (3, 4):
        faces = np.flatnonzero(sizes == width)
        raster[starts[faces]] = offsets[faces, None] + [0, 1, 2]
        if width == 4:
            raster[starts[faces]+1] = offsets[faces, None] + [0, 2, 3]
    for face in np.flatnonzero(sizes > 4):
        local = None if corner_rasters is None else corner_rasters.get(face)
        if local is None and positions is not None:
            from .polygon_merge import _triangulate
            local = _triangulate(positions[corners[offsets[face]:offsets[face+1]]])
        if local is None:
            raise TopologyError('cannot triangulate this polygon outline')
        raster[starts[face]:starts[face+1]] = local + offsets[face]
    return corners, offsets, raster


def boundary_edges(corners, offsets):
    following = np.arange(1, len(corners)+1)
    following[offsets[1:]-1] = offsets[:-1]
    return np.column_stack((corners, corners[following]))


def _arrays(positions, normals, triangles):
    pos = np.asarray(positions)
    tri = np.asarray(triangles)
    norm = None if normals is None else np.asarray(normals)
    if pos.ndim != 2 or pos.shape[1] != 3 or pos.dtype.kind not in 'fiu':
        raise TopologyError('positions must be a finite numeric Nx3 array')
    if not np.isfinite(pos).all():
        raise TopologyError('positions contain non-finite coordinates')
    if tri.ndim != 2 or tri.shape[1] != 3 or tri.dtype.kind not in 'iu':
        raise TopologyError('triangles must be an integer Mx3 array')
    if tri.size and (tri.min() < 0 or tri.max() >= len(pos)):
        raise TopologyError('triangle vertex index outside positions array')
    if norm is not None:
        if norm.shape != pos.shape or norm.dtype.kind not in 'fiu':
            raise TopologyError('normals must be None or a numeric Nx3 array')
        if not np.isfinite(norm).all():
            raise TopologyError('normals contain non-finite components')
    return pos, norm, tri


def _as_exact_float64(values, label):
    # GLB inputs are float32; arbitrary callers must not silently lose integer
    # low bits or extended-precision geometry when requesting a new layout.
    if values.dtype.kind in 'iu' and np.any((values > 2**53) | (values < -2**53)):
        raise TopologyError(f'{label} integer coordinates/components exceed the exact float64 input range')
    with np.errstate(over='ignore', invalid='ignore'):
        converted = np.asarray(values, dtype=np.float64)
    if not np.isfinite(converted).all():
        raise TopologyError(f'{label} cannot be represented as finite float64')
    if values.dtype.kind == 'f' and values.dtype.itemsize > 8 and not np.array_equal(converted.astype(values.dtype), values):
        raise TopologyError(f'{label} cannot be represented exactly as float64')
    return converted


def _scaled_geometry(pos, tri):
    """Validate exact/numerically collapsed area, without a skinny-face cutoff."""
    with np.errstate(over='ignore', invalid='ignore', divide='ignore'):
        a = pos[tri[:, 0]]
        ab = pos[tri[:, 1]] - a
        ac = pos[tri[:, 2]] - a
        scale = np.maximum(np.max(np.abs(ab), axis=1), np.max(np.abs(ac), axis=1))
        cross = np.cross(ab / scale[:, None], ac / scale[:, None])
        size = np.hypot.reduce(cross, axis=1)
    invalid = (~np.isfinite(scale)) | (~np.isfinite(size)) | (size == 0)
    if invalid.any():
        first = int(np.flatnonzero(invalid)[0])
        raise TopologyError(f'source triangle {first} has zero or numerically unrepresentable area; no faces were removed')
    return cross / size[:, None], scale


def _edge_data(tri):
    directed = tri[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2)
    keys = np.sort(directed, axis=1)
    unique, inverse, counts = np.unique(keys, axis=0, return_inverse=True, return_counts=True)
    return directed, unique, inverse, counts


def _dyadic_integers(values):
    ratios = [float(x).as_integer_ratio() for x in np.asarray(values).ravel()]
    denominator = max(d for _, d in ratios)
    return [n * (denominator // d) for n, d in ratios]


def _exactly_coplanar(points):
    """Exact predicate on the supplied binary floating-point coordinates.

    A fast nonzero determinant rejects obvious folds. Near zero uses integer
    arithmetic on the exact dyadic coordinates: no flattening tolerance and
    no accidental acceptance of a tiny but real fold after cancellation.
    """
    if np.any(np.all(points == points[0], axis=0)):
        return True
    delta = points[1:] - points[0]
    scale = float(np.max(np.abs(delta)))
    if not math.isfinite(scale) or scale == 0:
        return False
    a, b, c = delta / scale
    products = (a[0]*b[1]*c[2], a[1]*b[2]*c[0], a[2]*b[0]*c[1],
                -a[2]*b[1]*c[0], -a[1]*b[0]*c[2], -a[0]*b[2]*c[1])
    det = math.fsum(float(x) for x in products)
    if abs(det) > 64 * np.finfo(float).eps * math.fsum(abs(float(x)) for x in products):
        return False
    ints = _dyadic_integers(points)
    origin = ints[:3]
    a, b, c = [[ints[3*i+j] - origin[j] for j in range(3)] for i in (1, 2, 3)]
    return (a[0]*(b[1]*c[2]-b[2]*c[1]) - a[1]*(b[0]*c[2]-b[2]*c[0])
            + a[2]*(b[0]*c[1]-b[1]*c[0])) == 0


def _acceptable_quad(points, reference):
    # Conservative fixed gates, intentionally rejecting slivers/near-collinear
    # corners. They govern optional pairing, not validity of source triangles.
    edges = np.roll(points, -1, axis=0) - points
    scale = float(np.max(np.abs(edges)))
    if not math.isfinite(scale) or scale == 0:
        return False
    edges = edges / scale
    lengths = np.hypot.reduce(edges, axis=1)
    if lengths.min() == 0 or lengths.max() / lengths.min() > 10:
        return False
    turns = np.einsum('ij,j->i', np.cross(edges, np.roll(edges, -1, axis=0)), reference)
    if not np.all(turns > 0):
        return False
    cosines = np.einsum('ij,ij->i', -np.roll(edges, 1, axis=0), edges) / (np.roll(lengths, 1) * lengths)
    if np.any(np.abs(cosines) > math.cos(math.radians(10))):
        return False
    return _exactly_coplanar(points)


def _normal_field_compatible(points, normals, reference):
    """Require the same unnormalized affine normal field for either diagonal.

    At the intersection of diagonals 0-2 and 1-3, their linearly interpolated
    normals must be identical. On a convex planar quad this is equivalent to
    one affine field on the whole polygon. Exact dyadic arithmetic prevents
    a tolerance from hiding a small real shading change. Constant normals
    and planar cylinder strips with matching endpoint normals are supported.
    """
    if normals is None or np.all(normals == normals[0]):
        return True
    axes = [i for i in range(3) if i != int(np.argmax(np.abs(reference)))]
    coords = _dyadic_integers(points[:, axes])
    a, b, c, d = [coords[2*i:2*i+2] for i in range(4)]
    u = [c[i]-a[i] for i in range(2)]
    v = [d[i]-b[i] for i in range(2)]
    x = [b[i]-a[i] for i in range(2)]
    def determinant(first, second):
        return first[0]*second[1]-first[1]*second[0]
    denominator = determinant(u, v)
    if denominator == 0:
        return False
    s_num, t_num = determinant(x, v), determinant(x, u)
    values = _dyadic_integers(normals)
    n0, n1, n2, n3 = [values[3*i:3*i+3] for i in range(4)]
    return all(denominator*(n0[i]-n1[i]) + s_num*(n2[i]-n0[i]) - t_num*(n3[i]-n1[i]) == 0
               for i in range(3))


def _mixed(pos, norm, tri, unit_normals, metrics):
    directed, unique, inverse, counts = _edge_data(tri)
    # Stable edge and source ordering makes pairing repeatable. Unmatched
    # triangles are retained, even when a larger quad count was possible.
    order = np.argsort(inverse, kind='stable')
    starts = np.cumsum(np.r_[0, counts[:-1]])
    partner = np.full(len(tri), -1, dtype=np.int64)
    paired_quads = np.empty((len(tri), 4), dtype=np.int64)
    pairs = 0
    normal_rejections = 0
    for edge_id in np.flatnonzero(counts == 2):
        first, second = order[starts[edge_id]:starts[edge_id] + 2]
        t0, t1 = int(first // 3), int(second // 3)
        if partner[t0] >= 0 or partner[t1] >= 0:
            continue
        a, b = (int(i) for i in directed[first])
        if not np.array_equal(directed[second], (b, a)):
            continue
        c = int(tri[t0, (first % 3 + 2) % 3])
        d = int(tri[t1, (second % 3 + 2) % 3])
        ring = (a, d, b, c)
        if len(set(ring)) != 4 or not _acceptable_quad(pos[list(ring)], unit_normals[t0]):
            continue
        if not _normal_field_compatible(pos[list(ring)], None if norm is None else norm[list(ring)], unit_normals[t0]):
            normal_rejections += 1
            continue
        partner[t0] = t1
        partner[t1] = t0
        paired_quads[min(t0, t1)] = ring
        pairs += 1
    metrics.update(paired_source_triangle_pairs=pairs, input_boundary_edges=int((counts == 1).sum()),
                   input_nonmanifold_edges=int((counts > 2).sum()), output_quads=pairs,
                   output_triangles=len(tri)-2*pairs, output_polygons=len(tri)-pairs,
                   source_edge_index_count=len(unique), coplanarity='exact encoded-coordinate determinant',
                   normal_field_pair_rejections=normal_rejections,
                   normal_field_rule='exact affine field compatible with either diagonal')
    if pairs == 0:
        return TopologyResult(pos, norm, tri, np.arange(len(tri), dtype=np.int64)[:, None], metrics)
    indices = np.empty(3*len(tri)-2*pairs, dtype=np.int64)
    offsets = np.empty(len(tri)-pairs+1, dtype=np.int64)
    sources = np.empty(len(tri), dtype=np.int64)
    source_offsets = np.empty_like(offsets)
    face = cursor = source_cursor = 0
    offsets[0] = source_offsets[0] = 0
    for i, triangle in enumerate(tri):
        other = int(partner[i])
        if 0 <= other < i:
            continue
        row = paired_quads[i] if other >= 0 else triangle
        indices[cursor:cursor+len(row)] = row
        cursor += len(row)
        sources[source_cursor] = i
        source_cursor += 1
        if other >= 0:
            sources[source_cursor] = other
            source_cursor += 1
        face += 1
        offsets[face] = cursor
        source_offsets[face] = source_cursor
    return TopologyResult(pos, norm, IndexRows(indices, offsets), IndexRows(sources, source_offsets), metrics)


def _normal_means(norm, indices, kind):
    values = norm[indices]
    scale = np.max(np.abs(values), axis=(1, 2))
    scaled = values / scale[:, None, None]
    means = np.mean(scaled, axis=1)
    lengths = np.hypot.reduce(means, axis=1)
    bad = (~np.isfinite(lengths)) | (lengths == 0)
    if bad.any():
        first = int(np.flatnonzero(bad)[0])
        raise TopologyError(f'{kind} {first} has cancelling interpolated normals; cannot invent a normal')
    return means / lengths[:, None]


def _all_quads(pos, norm, tri, unit_normals, scales, metrics, max_vertices):
    _, edges, inverse, counts = _edge_data(tri)
    n, e, m = len(pos), len(edges), len(tri)
    if n+e+m > max_vertices:
        raise TopologyError(f'all-quad layout needs {n+e+m} vertices, exceeding limit {max_vertices}')
    out = np.empty((n+e+m, 3), dtype=np.float64)
    out[:n] = pos
    out[n:n+e] = pos[edges[:, 0]] + (pos[edges[:, 1]] - pos[edges[:, 0]])*.5
    out[n+e:] = pos[tri[:, 0]] + (pos[tri[:, 1]]-pos[tri[:, 0]])/3 + (pos[tri[:, 2]]-pos[tri[:, 0]])/3
    if not np.isfinite(out).all():
        raise TopologyError('subdivision coordinates are not representable as finite float64')
    mid = inverse.reshape(-1, 3) + n
    centre = np.arange(m, dtype=np.int64) + n+e
    polygons = np.empty((m, 3, 4), dtype=np.int64)
    for k in range(3):
        polygons[:, k] = np.column_stack((tri[:, k], mid[:, k], centre, mid[:, (k-1) % 3]))
    # A few valid-but-tiny triangles cannot be subdivided at a large origin in
    # float64. Refuse the whole request; do not silently omit their faces.
    residual_max = 0.
    bound_max = 0.
    for start in range(0, m, 16384):
        end = min(m, start+16384)
        points = out[polygons[start:end]]
        local = (points-pos[tri[start:end, 0]][:, None, None, :]) / scales[start:end, None, None, None]
        edge = np.roll(local, -1, axis=2) - local
        turn = np.einsum('mfkj,mj->mfk', np.cross(edge, np.roll(edge, -1, axis=2)), unit_normals[start:end])
        failed = np.any((turn <= 0) | ~np.isfinite(turn), axis=(1, 2))
        if failed.any():
            first = start + int(np.flatnonzero(failed)[0])
            raise TopologyError(f'subdivision of source triangle {first} collapses or reverses at float64 precision; no faces were removed')
        delta = points-pos[tri[start:end, 0]][:, None, None, :]
        residual = np.abs(np.einsum('mfkj,mj->mfk', delta, unit_normals[start:end]))
        residual_max = max(residual_max, float(residual.max(initial=0)))
        # Conservative arithmetic estimate, in source-coordinate units. This
        # includes point construction and the plane-distance calculation.
        magnitude = np.max(np.abs(pos[tri[start:end]]), axis=(1, 2))
        bound = 64*np.finfo(float).eps*(magnitude+scales[start:end])
        if np.any(residual > bound[:, None, None]):
            raise TopologyError('subdivision exceeded the float64 source-plane rounding bound')
        bound_max = max(bound_max, float(bound.max(initial=0)))
    out_normals = None
    if norm is not None:
        used = np.unique(tri)
        if np.any(np.max(np.abs(norm[used]), axis=1) == 0):
            first = int(used[np.flatnonzero(np.max(np.abs(norm[used]), axis=1) == 0)[0]])
            raise TopologyError(f'source vertex {first} has a zero normal')
        out_normals = np.empty_like(out)
        out_normals[:n] = norm
        out_normals[n:n+e] = _normal_means(norm, edges, 'source edge')
        out_normals[n+e:] = _normal_means(norm, tri, 'source triangle')
    metrics.update(output_vertices=len(out), output_polygons=3*m, output_quads=3*m, output_triangles=0,
                   added_vertices=e+m, shared_edge_midpoints=e, input_boundary_edges=int((counts == 1).sum()),
                   input_nonmanifold_edges=int((counts > 2).sum()), output_boundary_edges=int(2*(counts == 1).sum()),
                   source_edge_index_count=e, max_new_vertex_plane_distance=residual_max,
                   surface_rounding_bound=bound_max,
                   normal_interpolation='normalized source barycentric samples; original vertex normals unchanged; continuous normal field may differ' if norm is not None else 'not provided')
    return TopologyResult(out, out_normals, polygons.reshape(-1, 4), np.repeat(np.arange(m), 3)[:, None], metrics)


def _limit(name, default):
    """Resolve an optional environment override for a size guard."""
    text = os.environ.get(name)
    if not text:
        return default
    try:
        value = int(text)
    except ValueError:
        value = -1
    if value < 0:
        raise TopologyError(f'{name} must be a nonnegative integer, got {text!r}')
    return value


def _cad_output_bound(runs):
    """Upper bound on the polygons a recorded CAD run list can produce.

    ``plane_cells`` states its cells outright, a ``grid`` run emits one polygon
    per triangle pair, and every other kind hands its triangles to the generic
    merge, which never returns more polygons than it was given triangles.
    Returns ``None`` if the list is malformed; the detailed check in
    ``_cad_layout`` then reports it.
    """
    try:
        bound = 0
        for run in runs:
            kind, count = run[0], run[1]
            if kind == 'plane_cells' and len(run) > 3:
                bound += len(run[3])
            elif kind == 'grid':
                bound += (int(count)+1)//2
            else:
                bound += int(count)
        return bound
    except (TypeError, ValueError, IndexError):
        return None


def layout_limits():
    """Faces and vertices a layout may hold, so a caller can decide up front.

    A part that is already too dense for a polygon layout is refused here, after
    its cells were built. Callers that can degrade the part to triangles ask for
    the same numbers first instead of paying for the build and failing.
    """
    return (_limit('FORGEBRIDGE_MAX_FACES', 3_000_000),
            _limit('FORGEBRIDGE_MAX_VERTICES', 16_000_000))


def build_topology(positions, normals, triangles, mode='triangles', *, max_output_faces=None,
                   max_output_vertices=None, max_working_bytes=None, cad_runs=None, cad_axes=None):
    """Return a layout without mutating inputs, or fail without deleting faces.

    Call once per material primitive. The API has no UV/material attributes;
    callers must keep such seams in separate vertex IDs/primitives. No mode
    fixes pre-existing open/nonmanifold edges or assumes identical positions
    should be welded. ``source_triangles`` lists source row IDs per polygon.
    Memory/face limits apply before major allocations; the working-memory
    estimate is conservative bookkeeping, not an operating-system guarantee.
    """
    if mode not in MODES:
        raise TopologyError(f'unsupported polygon mode {mode!r}; expected one of {MODES}')
    if max_output_faces is None:
        max_output_faces = _limit('FORGEBRIDGE_MAX_FACES', 3_000_000)
    if max_output_vertices is None:
        max_output_vertices = _limit('FORGEBRIDGE_MAX_VERTICES', 16_000_000)
    if max_working_bytes is None:
        max_working_bytes = _limit('FORGEBRIDGE_MAX_WORKING_MB', 512)*1024*1024
    for name, value in (('max_output_faces', max_output_faces), ('max_output_vertices', max_output_vertices),
                        ('max_working_bytes', max_working_bytes)):
        if not isinstance(value, (int, np.integer)) or value < 0:
            raise TopologyError(f'{name} must be a nonnegative integer')
    pos, norm, tri = _arrays(positions, normals, triangles)
    n, m = len(pos), len(tri)
    output_faces = m*3 if mode == 'quads' else m
    work, vertex_cost = m, n
    if cad_runs and mode == 'ngons':
        # A recorded run list states how the primitive is assembled: the cell
        # count is the real polygon count, and the triangles are consumed one run
        # at a time. ``_cad_layout`` reads the caller's position array in place
        # and never copies the whole triangle array, so neither bound scales with
        # the primitive. Charging the source triangles for the output rejected
        # dense CAD parts whose paving collapses millions of triangles into a few
        # thousand cells -- a 14 M-triangle part was refused although its cells
        # number in the tens of thousands.
        bound = _cad_output_bound(cad_runs)
        if bound is not None and bound < output_faces:
            output_faces = bound
            work = max((run[1] for run in cad_runs), default=0)
            vertex_cost = 0
    if output_faces > max_output_faces or n > max_output_vertices:
        raise TopologyError(f'polygon layout exceeds configured face/vertex limit ({output_faces} faces, {n} source vertices); raise FORGEBRIDGE_MAX_FACES or FORGEBRIDGE_MAX_VERTICES to accept it')
    estimate = (320*work+80*vertex_cost+48*output_faces) if mode != 'triangles' else 8*m
    if estimate > max_working_bytes:
        raise TopologyError(f'polygon layout working-memory estimate {estimate} bytes exceeds limit {max_working_bytes}; raise FORGEBRIDGE_MAX_WORKING_MB to accept it')
    metrics = dict(mode=mode, method={'triangles':'source_triangles_unchanged',
                   'quads_triangles':'conservative_exact_coplanar_pairing',
                   'ngons':'bounded_planar_regions_with_trimmed_outlines',
                   'quads':'conforming_triangle_midpoint_centroid_subdivision'}[mode],
                   source_triangles=m, source_vertices=n, output_vertices=n, output_polygons=m,
                   output_triangles=m, output_quads=0, added_vertices=0,
                   surface_rounding_bound=0., max_new_vertex_plane_distance=0.,
                   analytic_cad_equality_claimed=False, estimated_working_bytes=estimate,
                   topology_scope='vertex indices within one primitive; coincident attribute-seam vertices stay distinct')
    if mode == 'triangles' or m == 0:
        return TopologyResult(pos, norm, tri, np.arange(m, dtype=np.int64)[:, None], metrics)
    if cad_runs and mode in ('quads_triangles','ngons'):
        return _cad_layout(pos,norm,tri,mode,cad_runs,metrics)
    work = _as_exact_float64(pos, 'positions')
    normals_work = None if norm is None else _as_exact_float64(norm, 'normals')
    tri_work = np.asarray(tri, dtype=np.int64)
    unit_normals, scales = _scaled_geometry(work, tri_work)
    if mode == 'ngons':
        from .polygon_merge import merge
        return merge(work, normals_work, tri_work, unit_normals, metrics, cad_axes)
    if mode == 'quads_triangles':
        # Pairing operates on float64 but returns the exact original arrays.
        result = _mixed(work, norm, tri_work, unit_normals, metrics)
        return TopologyResult(pos, norm, result.polygons, result.source_triangles, result.metrics)
    return _all_quads(work, normals_work, tri_work, unit_normals, scales, metrics, max_output_vertices)


def _group_ring(corners):
    """Boundary ring of one triangle group, or ``None`` when it does not close.

    Only the group's own directed edges are used: two cells may touch at a
    vertex, which is legal for the surface but would make a global incidence
    check reject a perfectly closed cell.
    """
    directed = Counter()
    for a, b in np.vstack(
        (corners[:, [0, 1]], corners[:, [1, 2]], corners[:, [2, 0]])
    ).tolist():
        directed[(a, b)] += 1
    border = {}
    for (a, b), uses in directed.items():
        if uses != 1 or (b, a) in directed:
            continue
        border[a] = b
    if len(border) < 3 or len(border) != sum(1 for (a, b) in directed
                                             if (b, a) not in directed):
        return None
    start = next(iter(border))
    ring = [start]
    vertex = border.pop(start)
    while vertex != start:
        if vertex not in border:
            return None
        ring.append(vertex)
        vertex = border.pop(vertex)
    if border:
        return None
    return np.asarray(ring, dtype=np.int64)


def _strip_polygon(pos, part):
    """Recover one recorded row when its triangles tile a simple projected disk."""
    from .polygon_merge import _cross, _plane_coordinates, _simple
    ring = _group_ring(part)
    if ring is None or len(ring) != len(part) + 2:
        return None
    corner = {v: i for i, v in enumerate(ring)}
    if any(v not in corner for v in np.unique(part)):
        return None
    local = np.array([[corner[v] for v in tri] for tri in part])
    xy = _plane_coordinates(np.asarray(pos[ring], dtype=float))
    if xy is None or not _simple(xy):
        return None
    a, b, c = xy[local].transpose(1, 0, 2)
    if np.any(_cross(b - a, c - a) <= 0):
        return None
    if len(ring) == 4:
        # Consumers may triangulate a quad along either diagonal. Reject a
        # concavity, and put our shared diagonal at corners 0 and 2 for preview.
        sides = np.roll(xy, -1, axis=0) - xy
        if np.any(_cross(sides, np.roll(sides, -1, axis=0)) <= 0):
            return None
        if np.count_nonzero(local == 0) == 1:
            ring = np.roll(ring, -1)
            local = (local - 1) % 4
    return ring, local


def _plane_cell_rings(pos, part, norm, sizes, base):
    """Boundary ring of each recorded opening cell.

    The cells come from ``cad_cells._plane_groups``: one cell per opening split
    above and below it, with each cell's triangles stored consecutively.  A cell
    whose region does not close into a single loop is emitted as its triangles,
    so the mesh never loses coverage.
    """
    offset = 0
    for size in sizes:
        rows = np.arange(offset, offset + size, dtype=np.int64)
        offset += size
        if size > 1:
            ring = _group_ring(part[rows])
            if ring is not None:
                yield ring, base + rows
                continue
        for row in rows:
            yield part[row], np.array([base + row])


def _cad_layout(pos, norm, tri, mode, runs, metrics):
    """Restore CAD cell outlines while retaining the recorded triangle coverage."""
    polygons, sources, rasters = [], [], {}
    start = guarded = 0
    max_warp = 0.
    for run in runs:
        if len(run) not in (2, 3, 4):
            raise TopologyError('invalid CAD face run')
        kind, count = run[:2]
        if kind not in ('grid', 'plane', 'pole', 'plane_cells', 'trim', 'strip') or type(count) is not int or not 0 < count <= len(tri)-start:
            raise TopologyError('invalid CAD cell range')
        part = tri[start:start+count]
        if kind == 'plane_cells' and mode != 'ngons':
            # The per-opening cells are an n-gon layout; the other modes must keep
            # their own guarantee (pairs only), so the run falls back to a plain
            # planar region and goes through the same builder as a ``plane`` run.
            kind, run = 'plane', ('plane', count, run[2])
        if kind == 'strip' and mode == 'ngons' and count > 1:
            row = _strip_polygon(pos, part)
            if row is not None:
                ring, local = row
                if len(ring) > 4:
                    rasters[len(polygons)] = local
                polygons.append(ring)
                sources.append(np.arange(start, start + count))
                start += count
                continue
        if kind == 'plane_cells':
            for ring, group in _plane_cell_rings(pos, part, norm, run[3], start):
                polygons.append(ring)
                sources.append(group)
        elif kind == 'grid':
            paired = (
                count % 2 == 0
                and np.array_equal(part[::2, 0], part[1::2, 0])
                and np.array_equal(part[::2, 2], part[1::2, 1])
            )
            if not paired:
                # A cell pair whose halves did not survive in order: walk the run
                # and rebuild each cell from its own boundary instead of trusting
                # the recorded sequence.  A grid point that coincides with its
                # neighbour -- a BSpline row folding back on itself -- collapses
                # its cell to one triangle, and ``cad_cells._grid_mesh`` drops the
                # zero-area half: the run then holds one triangle where a pair
                # stood, and its length can be odd.  The two halves of a cell
                # share its diagonal, so they close a four-corner ring; two
                # triangles from different cells never do, whatever winding the
                # face was appended with.  A triangle that closes nothing is a
                # cell that lost its other half and stays the triangle it is.
                cell = 0
                while cell < count:
                    origin = start + cell
                    ring = None
                    if cell + 1 < count:
                        ring = _group_ring(part[cell:cell + 2])
                        if ring is not None and len(ring) != 4:
                            ring = None
                    if ring is not None:
                        polygons.append(ring)
                        sources.append((origin, origin + 1))
                        cell += 2
                    else:
                        polygons.append(part[cell])
                        sources.append((origin,))
                        cell += 1
                        guarded += 1
                start += count
                continue
            quads = np.column_stack((part[::2], part[1::2, 2]))
            points = np.asarray(pos[quads], dtype=float)
            a, b, c, d = points.transpose(1, 0, 2)
            source_cross = np.cross(b-a, c-a)
            reference = source_cross + np.cross(c-a, d-a)
            # An FBX consumer may draw the other diagonal. Preserve our two triangles if that diagonal folds a cell.
            safe = ((np.einsum('ij,ij->i', np.cross(b-a, d-a), reference) > 0)
                    & (np.einsum('ij,ij->i', np.cross(c-b, d-b), reference) > 0))
            if safe.any():
                scale = np.linalg.norm(source_cross[safe], axis=1)
                distances = np.abs(np.einsum('ij,ij->i', (d-a)[safe], source_cross[safe]))/np.maximum(scale,1e-300)
                max_warp = max(max_warp, float(distances.max()))
            for cell, corners in enumerate(quads):
                origin = start+2*cell
                if safe[cell]:
                    polygons.append(corners)
                    sources.append((origin, origin+1))
                else:
                    polygons.extend(tri[origin:origin+2])
                    sources.extend(((origin,), (origin+1,)))
                    guarded += 1
        else:
            ids, indices = np.unique(part, return_inverse=True)
            flat = build_topology(pos[ids], None if norm is None else norm[ids], indices.reshape(-1,3), mode,
                                  cad_axes=run[2] if len(run)==3 else None)
            if flat.vertex_ids is not None:
                ids = ids[flat.vertex_ids]
            offset = len(polygons)
            polygons.extend(ids[p] for p in flat.polygons)
            sources.extend(start+np.asarray(group) for group in flat.source_triangles)
            rasters.update({offset+i:r for i,r in (flat.corner_rasters or {}).items()})
        start += count
    if start != len(tri):
        raise TopologyError('incomplete CAD cell coverage')
    widths = np.array([len(p) for p in polygons])
    sizes = np.array([len(s) for s in sources])
    metrics.update(method='cad_iso_cells_with_planar_trim_outlines', output_polygons=len(widths),
                   output_quads=int(np.sum(widths==4)), output_triangles=int(np.sum(widths==3)),
                   output_ngons=int(np.sum(widths>4)), alternate_diagonal_folds_kept_as_triangles=guarded,
                   max_quad_fourth_corner_plane_distance_m=max_warp,
                   surface_bound_scope='sampled CAD corners with recorded raster diagonal')
    return TopologyResult(pos, norm, IndexRows(np.concatenate(polygons),np.r_[0,np.cumsum(widths)]),
                          IndexRows(np.concatenate(sources),np.r_[0,np.cumsum(sizes)]),metrics,rasters)

