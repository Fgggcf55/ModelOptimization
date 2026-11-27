"""Manual mesh surgery on one part mesh: delete vertices, edges, or everything
crossing a rectangle.  The result is a real triangle mesh (the rectangle's edges
are inserted by a later step); this module never invents geometry.

Coordinates and tolerances:
  * positions are the part-local metres carried by the GLB;
  * a rectangle is given as ``origin`` (a point on its plane), ``normal`` (plane
    normal), ``u``/``v`` (in-plane axes, optional) and ``half`` = [hu, hv];
  * an edge counts as crossing when both endpoints are within ``thickness`` of
    the plane and its projection crosses the rectangle.
"""
import json
import math
import os
import struct
from pathlib import Path

import numpy as np

from . import PRODUCT_NAME, __version__
from .glb import Scene


class MeshEditError(ValueError):
    """The requested edit would destroy the part; nothing was written."""


# ---------------------------------------------------------------- glTF writer

def _write_glb(path, positions, normals, indices, material, extras, name):
    indices = np.ascontiguousarray(indices, dtype=np.uint16 if len(positions) <= 65535 else np.uint32)
    positions = np.ascontiguousarray(positions, dtype='<f4')
    normals = np.ascontiguousarray(normals, dtype='<f4')
    blocks = bytearray()
    data = {'asset': {'version': '2.0', 'generator': PRODUCT_NAME + ' ' + __version__,
                      'extras': {'source_up': 'y', 'output_up': 'y', 'units': 'meter'}},
            'scene': 0, 'scenes': [{'nodes': [0]}],
            'nodes': [{'name': name, 'mesh': 0}],
            'meshes': [{'primitives': []}], 'accessors': [], 'bufferViews': [], 'materials': []}

    def add(array, target, metadata=None):
        nonlocal blocks
        start = len(blocks)
        blocks += array.tobytes()
        blocks += b'\0' * (-len(blocks) % 4)
        data['bufferViews'].append({'buffer': 0, 'byteOffset': start,
                                    'byteLength': array.nbytes, 'target': target})
        accessor = {'bufferView': len(data['bufferViews']) - 1, 'count': int(array.shape[0]),
                    'componentType': 5126, 'type': 'VEC3'}
        accessor.update(metadata or {})
        data['accessors'].append(accessor)
        return len(data['accessors']) - 1

    primitive = {'attributes': {}, 'mode': 4, 'extras': extras}
    primitive['attributes']['POSITION'] = add(
        positions, 34962, {'min': positions.min(0).tolist(), 'max': positions.max(0).tolist()})
    primitive['attributes']['NORMAL'] = add(normals, 34962)
    start = len(blocks)
    blocks += indices.tobytes()
    blocks += b'\0' * (-len(blocks) % 4)
    data['bufferViews'].append({'buffer': 0, 'byteOffset': start, 'byteLength': indices.nbytes,
                                'target': 34963})
    data['accessors'].append({'bufferView': len(data['bufferViews']) - 1, 'count': int(indices.size),
                              'componentType': 5123 if indices.dtype == np.uint16 else 5125,
                              'type': 'SCALAR'})
    primitive['indices'] = len(data['accessors']) - 1
    if material is not None:
        data['materials'].append(material)
        primitive['material'] = 0
    data['meshes'][0]['primitives'].append(primitive)
    data['buffers'] = [{'byteLength': len(blocks)}]
    raw = json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    raw += b' ' * (-len(raw) % 4)
    total = 28 + len(raw) + len(blocks)
    if total >= 2 ** 32:
        raise MeshEditError('编辑结果超过 GLB 4 GiB 上限。')
    temp = Path(str(path) + '.edit.tmp')
    with temp.open('wb') as stream:
        stream.write(struct.pack('<4sII', b'glTF', 2, total))
        stream.write(struct.pack('<I4s', len(raw), b'JSON'))
        stream.write(raw)
        stream.write(struct.pack('<I4s', len(blocks), b'BIN\0'))
        stream.write(blocks)
    os.replace(temp, path)


# ------------------------------------------------------------------- geometry

def _weld(pos, tri):
    unique, inverse = np.unique(pos, axis=0, return_inverse=True)
    tri = inverse.reshape(-1)[tri]
    keep = (tri[:, 0] != tri[:, 1]) & (tri[:, 1] != tri[:, 2]) & (tri[:, 0] != tri[:, 2])
    return unique, tri[keep]


def _compact(pos, tri):
    used, inverse = np.unique(tri, return_inverse=True)
    return pos[used], inverse.reshape(-1, 3)


def _boundary(tri):
    edges = np.sort(np.concatenate((tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]])), axis=1)
    unique, count = np.unique(edges, axis=0, return_counts=True)
    return int((count == 1).sum()), int((count > 2).sum())


def _face_normals(pos, tri):
    cross = np.cross(pos[tri[:, 1]] - pos[tri[:, 0]], pos[tri[:, 2]] - pos[tri[:, 0]])
    length = np.linalg.norm(cross, axis=1)
    return cross / np.maximum(length[:, None], 1e-30)


def _split_normals(pos, tri, angle_deg=5.0):
    """Average normals across edges, splitting at creases above ``angle_deg``.

    The angle is deliberately small. ``topology`` only merges two triangles when
    their normal field is the *same* affine field, so smoothing a flat face into
    the chamfer next to it makes every triangle near that chamfer unmergeable:
    on a 284-face panel a 45° split turned 7 036 remaining triangles into 16 112
    and 4 740 quads into 413, i.e. one patch made the whole part's wiring worse.
    At 5° a flat face keeps one constant normal (6 613 triangles, 4 588 quads,
    measured on the same panel), while CAD faces that were tessellated smooth
    keep the per-vertex normals they already had.
    """
    normals = _face_normals(pos, tri)
    corner_vertex = tri.reshape(-1)
    corner_face = np.repeat(np.arange(len(tri)), 3)
    parent = np.arange(len(corner_vertex))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    owner = {}
    edges = {}
    for f, face in enumerate(tri):
        for k in range(3):
            owner[(int(face[k]), f)] = 3 * f + k
            a, b = int(face[k]), int(face[(k + 1) % 3])
            edges.setdefault((min(a, b), max(a, b)), []).append(f)
    cosine = math.cos(math.radians(angle_deg))
    for (a, b), users in edges.items():
        if len(users) != 2:
            continue
        f0, f1 = users
        if float(np.dot(normals[f0], normals[f1])) < cosine:
            continue
        for vid in (a, b):
            c0, c1 = owner.get((vid, f0)), owner.get((vid, f1))
            if c0 is not None and c1 is not None and find(c0) != find(c1):
                parent[find(c1)] = find(c0)
    roots = np.array([find(i) for i in range(len(corner_vertex))])
    unique, group = np.unique(roots, return_inverse=True)
    weights = np.zeros((len(unique), 3))
    for f in range(len(tri)):
        for k in range(3):
            weights[group[3 * f + k]] += normals[f]
    weights /= np.maximum(np.linalg.norm(weights, axis=1)[:, None], 1e-30)
    first = np.full(len(unique), len(corner_vertex), dtype=np.int64)
    np.minimum.at(first, group, np.arange(len(corner_vertex)))
    positions = pos[corner_vertex[first]]
    indices = group.reshape(-1, 3)
    return positions, weights, indices


def _plain_material(material):
    value = json.loads(json.dumps(material))
    pbr = value.get('pbrMetallicRoughness')
    if isinstance(pbr, dict):
        pbr.pop('baseColorTexture', None)
        pbr.pop('metallicRoughnessTexture', None)
    for key in ('normalTexture', 'occlusionTexture', 'emissiveTexture'):
        value.pop(key, None)
    return value


def read_part(path):
    scene = Scene(path)
    try:
        nodes = [(i, w) for i, _, w in scene.walk() if 'mesh' in scene.nodes[i]]
        if len(nodes) != 1:
            raise MeshEditError('部件包含多个网格节点，暂不支持手工编辑。')
        node, world = nodes[0]
        mesh = scene.data['meshes'][scene.nodes[node]['mesh']]
        if len(mesh['primitives']) != 1:
            raise MeshEditError('部件包含多个材质，暂不支持手工编辑。')
        primitive = mesh['primitives'][0]
        if primitive.get('mode', 4) != 4 or 'indices' not in primitive:
            raise MeshEditError('部件网格不是三角形列表。')
        pos = scene.accessor(primitive['attributes']['POSITION']).astype(np.float64)
        tri = scene.accessor(primitive['indices']).ravel().astype(np.int64).reshape(-1, 3)
        material = None
        mats = scene.data.get('materials', [])
        if 'material' in primitive and primitive['material'] < len(mats):
            material = _plain_material(mats[primitive['material']])
        extras = json.loads(json.dumps(primitive.get('extras', {})))
        name = scene.nodes[node].get('name', '')
        # Weld here so vertex ids are stable for the caller and for edit_part.
        pos, tri = _weld(pos @ world[:3, :3].T + world[:3, 3], tri)
        return pos, tri, material, extras, name
    finally:
        scene.close()


def delete_vertices(pos, tri, ids):
    """Drop every triangle using one of ``ids``; unused vertices disappear."""
    if ids is None or not len(ids):
        return pos, tri, 0
    keep = ~np.isin(tri, np.asarray(ids, dtype=np.int64)).any(axis=1)
    removed = int((~keep).sum())
    if not keep.any():
        raise MeshEditError('删除这些顶点会移除整个部件。')
    pos, tri = _compact(pos, tri[keep])
    return pos, tri, removed


def delete_edges(pos, tri, pairs, *, keep_boundary=True):
    """Drop every triangle using one of the given edges.

    Boundary edges (one adjacent triangle) are kept: they are the rim of the part
    or of a hole, and removing them only punches a bigger hole. When every
    remaining triangle would go, nothing is deleted.
    """
    if pairs is None or not len(pairs) or not len(tri):
        return pos, tri, 0, 0
    edges = np.sort(np.asarray(pairs, dtype=np.int64).reshape(-1, 2), axis=1)
    stride = int(tri.max()) + 2
    face_edges = np.stack((np.sort(tri[:, [0, 1]], axis=1),
                           np.sort(tri[:, [1, 2]], axis=1),
                           np.sort(tri[:, [2, 0]], axis=1)), axis=1)
    face_flat = face_edges.reshape(-1, 2)
    key = edges[:, 0] * stride + edges[:, 1]
    face_key = face_flat[:, 0] * stride + face_flat[:, 1]
    order = np.argsort(face_key, kind='stable')
    sorted_keys = face_key[order]
    counts = np.searchsorted(sorted_keys, key)
    adjacent = np.zeros(len(key), dtype=np.int64)
    valid = counts < len(sorted_keys)
    same = np.zeros(len(key), dtype=bool)
    same[valid] = sorted_keys[counts[valid]] == key[valid]
    # count how many triangle sides use each requested edge (0, 1 or 2)
    starts = np.searchsorted(sorted_keys, key, side='left')
    ends = np.searchsorted(sorted_keys, key, side='right')
    adjacent = ends - starts
    skipped = int(np.sum(adjacent < 2)) if keep_boundary else 0
    usable = key[adjacent >= 2] if keep_boundary else key
    if not len(usable):
        return pos, tri, 0, skipped
    hit = np.isin(face_key, usable).reshape(-1, 3).any(axis=1)
    removed = int(hit.sum())
    if not removed:
        return pos, tri, 0, skipped
    if hit.all():
        return pos, tri, 0, skipped + int(len(edges) - len(usable))
    pos, tri = _compact(pos, tri[~hit])
    return pos, tri, removed, skipped


def _crossing_edges(pos, tri, spec):
    origin = np.asarray(spec['origin'], dtype=float)
    normal = np.asarray(spec['normal'], dtype=float)
    normal = normal / max(np.linalg.norm(normal), 1e-30)
    if 'u' in spec:
        u_axis = np.asarray(spec['u'], dtype=float)
    else:
        helper = np.array([1., 0., 0.]) if abs(normal[0]) < .9 else np.array([0., 1., 0.])
        u_axis = np.cross(normal, helper)
    u_axis = u_axis - normal * float(np.dot(u_axis, normal))
    u_axis /= max(np.linalg.norm(u_axis), 1e-30)
    v_axis = np.cross(normal, u_axis)
    half = np.asarray(spec['half'], dtype=float) if 'half' in spec else np.asarray(spec.get('size', [1, 1]), dtype=float) / 2
    thickness = float(spec.get('thickness', 1e-3))

    rel = pos - origin
    height = rel @ normal
    uu = rel @ u_axis
    vv = rel @ v_axis
    near = np.abs(height) <= thickness

    edges = np.unique(np.sort(np.concatenate((tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]])), axis=1), axis=0)
    a, b = edges[:, 0], edges[:, 1]
    crossing = np.zeros(len(edges), dtype=bool)
    both = near[a] & near[b]
    if both.any():
        idx = np.flatnonzero(both)
        p0 = np.stack((uu[a[idx]], vv[a[idx]]), axis=1)
        p1 = np.stack((uu[b[idx]], vv[b[idx]]), axis=1)
        # Liang–Barsky clip of each segment against the rectangle.
        d = p1 - p0
        t0 = np.zeros(len(idx))
        t1 = np.ones(len(idx))
        ok = np.ones(len(idx), dtype=bool)
        for axis, limit in ((0, half[0]), (1, half[1])):
            origin_c = p0[:, axis]
            delta = d[:, axis]
            with np.errstate(divide='ignore', invalid='ignore'):
                ta = (-limit - origin_c) / delta
                tb = (limit - origin_c) / delta
            low = np.minimum(ta, tb)
            high = np.maximum(ta, tb)
            parallel = np.abs(delta) < 1e-15
            inside = np.abs(origin_c) <= limit
            low = np.where(parallel, -np.inf, low)
            high = np.where(parallel, np.inf, high)
            ok &= ~parallel | inside
            t0 = np.maximum(t0, low)
            t1 = np.minimum(t1, high)
        ok &= (t0 <= t1) & (t1 >= 0) & (t0 <= 1)
        crossing[idx] = ok
    return edges[crossing], edges


def rect_from_drag(anchor, normal, u_hint, current):
    """Rectangle spec for a drag from ``anchor`` to ``current`` on a plane."""
    normal = np.asarray(normal, dtype=float)
    normal = normal / max(np.linalg.norm(normal), 1e-30)
    u_axis = np.asarray(u_hint, dtype=float)
    u_axis = u_axis - normal * float(np.dot(u_axis, normal))
    if np.linalg.norm(u_axis) < 1e-9:
        helper = np.array([1., 0., 0.]) if abs(normal[0]) < .9 else np.array([0., 1., 0.])
        u_axis = np.cross(normal, helper)
    u_axis /= max(np.linalg.norm(u_axis), 1e-30)
    v_axis = np.cross(normal, u_axis)
    delta = np.asarray(current, dtype=float) - np.asarray(anchor, dtype=float)
    du, dv = float(delta @ u_axis), float(delta @ v_axis)
    if max(abs(du), abs(dv)) <= 1e-9:
        return None
    origin = np.asarray(anchor, dtype=float) + u_axis * (du / 2) + v_axis * (dv / 2)
    return {'origin': origin.tolist(), 'normal': normal.tolist(), 'u': u_axis.tolist(),
            'half': [abs(du) / 2, abs(dv) / 2], 'width_mm': abs(du) * 1000,
            'height_mm': abs(dv) * 1000}


def _visible_edges(pos, tri, edges, eye, tol, chunk=64, limit=4000):
    """Keep only edges whose midpoint is the nearest surface along its view ray.

    Chunked on purpose: a dense part would otherwise allocate an
    edges x triangles array per step and stall the worker.
    """
    if not len(edges):
        return edges
    if len(edges) > limit:
        edges = edges[:limit]
    a, b, c = pos[tri[:, 0]], pos[tri[:, 1]], pos[tri[:, 2]]
    e1, e2 = b - a, c - a
    mid = (pos[edges[:, 0]] + pos[edges[:, 1]]) / 2
    keep = []
    for start in range(0, len(edges), chunk):
        part = mid[start:start + chunk]
        direction = part - eye
        distance = np.linalg.norm(direction, axis=1)
        direction = direction / np.maximum(distance[:, None], 1e-30)
        p = np.cross(direction[:, None, :], e2[None, :, :])
        det = np.einsum('tij,tij->ti', np.broadcast_to(e1, p.shape), p)
        eps = 1e-13 * np.linalg.norm(e1, axis=1)[None, :] * np.linalg.norm(p, axis=2)
        valid = np.abs(det) > eps
        inv = np.divide(1., det, out=np.zeros_like(det), where=valid)
        offset = eye[None, :, :] - a[None, :, :]
        u = np.einsum('tij,tij->ti', offset, p) * inv
        q = np.cross(offset, e1[None, :, :])
        v = np.einsum('tij,tj->ti', q, direction) * inv
        t = np.einsum('tij,tij->ti', e2[None, :, :], q) * inv
        valid &= (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9) & (t > 1e-9)
        t = np.where(valid, t, np.inf)
        nearest = t.min(axis=1)
        keep.append(nearest >= distance - tol)
    return edges[np.concatenate(keep)]


def _screen_edges(pos, tri, spec):
    matrix = np.asarray(spec['matrix'], dtype=float).reshape(4, 4)
    width, height = float(spec['width']), float(spec['height'])
    clip = np.c_[pos, np.ones(len(pos))] @ matrix.T
    w = clip[:, 3]
    safe = np.where(np.abs(w) < 1e-12, 1e-12, w)
    ndc = clip[:, :3] / safe[:, None]
    sx = (ndc[:, 0] * .5 + .5) * width
    sy = (1 - (ndc[:, 1] * .5 + .5)) * height
    x0, x1 = sorted((float(spec['rect'][0]), float(spec['rect'][2])))
    y0, y1 = sorted((float(spec['rect'][1]), float(spec['rect'][3])))
    inside = (sx >= x0) & (sx <= x1) & (sy >= y0) & (sy <= y1) & (w > 0)
    edges = np.unique(np.sort(np.concatenate((tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]])), axis=1), axis=0)
    candidates = edges[inside[edges[:, 0]] & inside[edges[:, 1]]]
    if spec.get('eye') is not None:
        candidates = _visible_edges(pos, tri, candidates, np.asarray(spec['eye'], dtype=float),
                                    float(spec.get('depth_tolerance', 1.5e-3)))
    return candidates, edges


# ------------------------------------------------------- rectangle hole patch

# A face counts as lying in the rectangle's plane when its normal is within 30
# degrees of it. Chamfers and hole walls stay on the safe side of that line.
_FLAT_COSINE = math.cos(math.radians(30.0))


class _Frame:
    """Plane frame of a rectangle: centre, normal and the two half sizes.

    The rectangle is axis aligned in the frame: |u| <= hu and |v| <= hv.
    """

    def __init__(self, spec):
        origin = np.asarray(spec['origin'], dtype=float).reshape(3)
        normal = np.asarray(spec['normal'], dtype=float).reshape(3)
        length = float(np.linalg.norm(normal))
        if not np.isfinite(length) or length <= 1e-12:
            raise MeshEditError('矩形所在平面的法线无效。')
        normal = normal / length
        axis = spec.get('u')
        if axis is None:
            helper = np.array([1., 0., 0.]) if abs(normal[0]) < .9 else np.array([0., 1., 0.])
            axis = np.cross(normal, helper)
        axis = np.asarray(axis, dtype=float).reshape(3)
        axis = axis - normal * float(np.dot(axis, normal))
        size = float(np.linalg.norm(axis))
        if size <= 1e-12:
            raise MeshEditError('矩形的方向无效。')
        half = spec.get('half')
        if half is None:
            box = spec.get('size') or [1., 1.]
            half = [float(box[0]) / 2., float(box[1]) / 2.]
        self.origin = origin
        self.normal = normal
        self.u = axis / size
        self.v = np.cross(normal, self.u)
        self.hu = abs(float(half[0]))
        self.hv = abs(float(half[1]))
        if self.hu <= 0 or self.hv <= 0:
            raise MeshEditError('矩形尺寸为零。')
        self.tolerance = max(1e-7, 1e-5 * max(self.hu, self.hv))

    def project(self, pos):
        """Local (u, v) coordinates and signed height above the plane."""
        rel = np.asarray(pos, dtype=float) - self.origin
        return np.stack((rel @ self.u, rel @ self.v), axis=1), rel @ self.normal

    def corner(self, a, b):
        return self.origin + self.u * a + self.v * b


class _Pool:
    """Vertex pool that welds by position so clipped edges never crack.

    Two triangles sharing an edge must produce the *same* new vertex where that
    edge leaves the rectangle; rounding to 1e-9 m (one nanometre) collapses the
    duplicate that float64 interpolation would otherwise create. Local
    coordinates are kept alongside, because a vertex born during clipping has no
    entry in the array computed before the cut.
    """

    def __init__(self, pos, frame, candidates=None):
        self.base = np.asarray(pos, dtype=float)
        self.frame = frame
        self.base_uv, self.base_height = frame.project(self.base)
        self.extra = []
        self.extra_uv = []
        self.index = {}
        self.cuts = {}
        # Only vertices near the rectangle can be met by a cut, so welding does
        # not have to walk the whole part: a multi-million-triangle mesh would
        # otherwise spend its time in this loop, before any cutting starts.
        for i in (np.arange(len(self.base)) if candidates is None else candidates):
            self.index.setdefault(self._key(self.base[i]), int(i))

    @staticmethod
    def _key(p):
        return (round(float(p[0]), 9), round(float(p[1]), 9), round(float(p[2]), 9))

    def position(self, v):
        return self.base[v] if v < len(self.base) else self.extra[v - len(self.base)]

    def uv_of(self, v):
        return self.base_uv[v] if v < len(self.base_uv) else self.extra_uv[v - len(self.base_uv)]

    @property
    def pos(self):
        return np.concatenate((self.base, np.asarray(self.extra, dtype=float))) \
            if self.extra else self.base

    def add(self, p):
        p = np.asarray(p, dtype=float)
        key = self._key(p)
        found = self.index.get(key)
        if found is None:
            found = len(self.base) + len(self.extra)
            self.extra.append(p)
            self.index[key] = found
            rel = p - self.frame.origin
            self.extra_uv.append([float(rel @ self.frame.u), float(rel @ self.frame.v)])
        return found

    def between(self, a, b, da, db):
        t = da / (da - db)
        found = self.add(self.position(a) + (self.position(b) - self.position(a)) * t)
        if found != a and found != b:
            # Remember every split so a neighbour that was not clipped still
            # picks the vertex up (otherwise the two sides tee off each other).
            self.cuts.setdefault((a, b) if a < b else (b, a), []).append(found)
        return found

    def coordinates(self):
        return (np.concatenate((self.base_uv, np.asarray(self.extra_uv, dtype=float)))
                if self.extra_uv else self.base_uv)


def _tidy(poly):
    """Drop repeated neighbours: a vertex sitting exactly on a cut line would
    otherwise be echoed by its own intersection point and create zero-length edges."""
    out = []
    for v in poly:
        if not out or out[-1] != v:
            out.append(v)
    while len(out) > 1 and out[0] == out[-1]:
        out.pop()
    return out


def _clip(poly, values, pool):
    """Split a polygon by ``value >= 0``; both halves keep the crossing vertex."""
    upper, lower = [], []
    count = len(poly)
    for k in range(count):
        a, b = poly[k], poly[(k + 1) % count]
        da, db = values[a], values[b]
        inside_a, inside_b = da >= 0.0, db >= 0.0
        (upper if inside_a else lower).append(a)
        if inside_a != inside_b:
            crossing = pool.between(a, b, da, db)
            upper.append(crossing)
            lower.append(crossing)
    return _tidy(upper), _tidy(lower)


def _fan(out, poly):
    """Triangulate a convex polygon; clipping keeps every piece convex."""
    for k in range(1, len(poly) - 1):
        a, b, c = poly[0], poly[k], poly[k + 1]
        if a != b and b != c and a != c:
            out.append((a, b, c))


def _loops(pairs):
    """Walk an edge set into closed vertex loops (degree-2 chains only)."""
    adjacency = {}
    for a, b in pairs:
        adjacency.setdefault(a, []).append(b)
        adjacency.setdefault(b, []).append(a)
    loops, seen = [], set()
    for start in adjacency:
        if start in seen:
            continue
        loop = [start]
        seen.add(start)
        previous, current = None, start
        closed = False
        while True:
            options = [n for n in adjacency[current] if n != previous]
            if not options:
                break
            following = options[0]
            if following == start:
                closed = len(loop) >= 3
                break
            if following in seen:
                break
            loop.append(following)
            seen.add(following)
            previous, current = current, following
        if closed:
            loops.append(loop)
    return loops


def _subset_border(faces):
    """Vertex pairs used by exactly one of ``faces``: the rim of that subset."""
    edges = np.sort(np.concatenate((faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]])), axis=1)
    unique, count = np.unique(edges, axis=0, return_counts=True)
    return unique[count == 1]


def _signed_area(loop, uv):
    total = 0.0
    for k in range(len(loop)):
        a = uv[loop[k]]
        b = uv[loop[(k + 1) % len(loop)]]
        total += a[0] * b[1] - b[0] * a[1]
    return total * .5


def _ccw(loop, uv):
    return loop if _signed_area(loop, uv) > 0 else loop[::-1]


def _bridge(outer, inner, uv, flip):
    """Bridge two nested loops with the cheapest ring of triangles.

    Both loops run the same way round, so the ring is walked as outer forward
    plus inner backward: that is what keeps every triangle's normal pointing
    the same way as the surface.

    Walking it greedily - always taking the shorter of the two next diagonals -
    is fine for two loops of similar density. It is not fine for a cut box: the
    box carries a burst of vertices wherever the part's own edges happen to be
    dense (a drilled cap is a fan from the plate corners, so its edges pile up
    near them). Greedy then alternates between the two loops, and the band fills
    as a staircase of folded lines instead of a fan. So the walk is solved
    properly: over every monotone staircase from the nearest pair back to
    itself, keep the one whose diagonals add up to the least length. A burst on
    one side then fills as a single fan from the opposite vertex - which is what
    a modeller would have drawn - and long diagonals only appear where the band
    actually is wide.
    """
    n, m = len(outer), len(inner)
    if n < 3 or m < 3:
        return []
    outer_points = uv[outer]
    inner_points = uv[inner]
    gaps = ((outer_points[:, None, :] - inner_points[None, :, :]) ** 2).sum(axis=2)
    start_i, start_j = (int(v) for v in np.unravel_index(int(np.argmin(gaps)), gaps.shape))
    ring = [int(outer[(start_i + k) % n]) for k in range(n)]
    hole = [int(inner[(start_j + k) % m]) for k in range(m)]
    a = np.asarray([uv[v] for v in ring] + [uv[ring[0]]], dtype=float)
    b = np.asarray([uv[v] for v in hole] + [uv[hole[0]]], dtype=float)
    # cost[i][j]: least diagonal length to triangulate the band up to the
    # diagonal (ring[i], hole[j]); step records which loop moved to get there.
    cost = np.full((n + 1, m + 1), np.inf)
    step = np.zeros((n + 1, m + 1), dtype=np.int8)
    cost[0, 0] = 0.0
    for i in range(n + 1):
        for j in range(m + 1):
            if i == 0 and j == 0:
                continue
            span = float(np.linalg.norm(a[i] - b[j]))
            if i and cost[i - 1, j] + span < cost[i, j]:
                cost[i, j] = cost[i - 1, j] + span
                step[i, j] = 1
            if j and cost[i, j - 1] + span < cost[i, j]:
                cost[i, j] = cost[i, j - 1] + span
                step[i, j] = 2
    triangles = []
    i, j = n, m
    while i or j:
        if step[i, j] == 1:
            triangles.append((ring[i - 1], ring[i % n], hole[j % m]))
            i -= 1
        else:
            triangles.append((ring[i % n], hole[(j - 1) % m], hole[j % m]))
            j -= 1
    if flip:
        triangles = [(x, z, y) for x, y, z in triangles]
    return triangles


def _orient(triangles, uv):
    """Reverse the few triangles that wind against the rest of a planar patch.

    A rim with a notch can hide a point behind its neighbour, and the fan then
    lays that sliver the other way round. Two sides of one planar patch must
    wind alike, so those are turned round rather than left as black specks.
    """
    if not triangles:
        return triangles, 0
    signed = []
    for a, b, c in triangles:
        p, q, r = uv[a], uv[b], uv[c]
        signed.append((q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]))
    common = 1 if sum(1 for s in signed if s > 0) >= sum(1 for s in signed if s < 0) else -1
    out, flipped = [], 0
    for (a, b, c), area in zip(triangles, signed):
        if area * common < 0:
            out.append((a, c, b))
            flipped += 1
        else:
            out.append((a, b, c))
    return out, flipped


def _thin(loop, uv, target, forced=()):
    """Decide which vertices of a boundary loop to collapse, evenly spaced.

    The hole rim of a drilled part carries a vertex every few degrees, and the
    ring around it inherits every one of them: eighty-odd spokes that read as a
    spider web. Collapsing most of them (into the previous kept vertex, so each
    entry is a legal half-edge collapse of a ring) leaves a low-poly hole that
    the four corners can actually cover. ``forced`` vertices - the corners of the
    cutting box - are never dropped, or the collar would lose its outline.

    Returns ``{doomed: keeper}``.
    """
    count = len(loop)
    if count <= target or target < 4:
        return {}
    forced = {int(v) for v in forced}
    start = next((k for k in range(count) if int(loop[k]) in forced), 0)
    order = [int(loop[(start + k) % count]) for k in range(count)]
    points = np.asarray([uv[v] for v in order] + [uv[order[0]]], dtype=float)
    steps = np.linalg.norm(np.diff(points, axis=0), axis=1)
    total = float(steps.sum())
    if total <= 0:
        return {}
    spacing = total / max(target - len(forced), 1)
    doomed = {}
    keeper = None
    previous = None
    travel = 0.0
    for k, v in enumerate(order):
        if keeper is None or v in forced:
            keeper = v
            previous = v
            travel = 0.0
            continue
        travel += float(steps[k - 1])
        if travel >= spacing:
            keeper = v
            previous = v
            travel = 0.0
        else:
            # each entry merges into the vertex before it, never into the far
            # keeper: a collapse is only legal along an edge
            doomed[v] = previous
    return doomed


def _lut(size, doomed):
    """Vertex remapping for a collapse, resolving chains of doomed vertices."""
    table = np.arange(size)
    for v in doomed:
        target = int(doomed[v])
        for _ in range(32):
            if target not in doomed or doomed[target] == target:
                break
            target = int(doomed[target])
        table[int(v)] = target
    return table


def _collapse_faces(faces, doomed):
    """Re-point faces off the doomed vertices and drop the ones that vanish."""
    if not doomed:
        return faces, 0
    out = _lut(int(faces.max()) + 1, doomed)[faces]
    keep = (out[:, 0] != out[:, 1]) & (out[:, 1] != out[:, 2]) & (out[:, 0] != out[:, 2])
    return out[keep], int((~keep).sum())


def _safe_thin(loop, uv, target, pos, faces, forced=()):
    """A thinning plan that never leaves a face with zero-length normals.

    Collapsing most of a ring is fine: the faces behind it are re-pointed and the
    quads of the hole wall become triangles of the same outline. But a face may
    also reach across to the point being merged, and then its three corners come
    out collinear - no area, no normal, and the viewport refuses the part with
    "存在零长度顶点法线". Such a vertex is left where it is: the rim is one point
    denser, which nobody notices, and the ring stays closed.
    """
    doomed = _thin(loop, uv, target, forced)
    if not doomed:
        return {}
    for _ in range(4):
        table = _lut(int(faces.max()) + 1, doomed)
        mapped = table[faces]
        flat = set()
        for index, face in enumerate(faces.tolist()):
            row = mapped[index]
            if row[0] == row[1] or row[1] == row[2] or row[0] == row[2]:
                continue                  # a face folded onto an edge, not a line
            a, b, c = pos[row[0]], pos[row[1]], pos[row[2]]
            if float(np.linalg.norm(np.cross(b - a, c - a))) > 1e-15:
                continue
            flat.update(v for v in face if v in doomed)
        if not flat:
            break
        doomed = {v: t for v, t in doomed.items() if v not in flat}
        if not doomed:
            break
    return doomed


def _corner_fan(rim, rect, uv):
    """Fan a loop out to the four corners of a rectangle.

    The rim is split into four sectors, one per corner, and each sector is
    fanned to its own corner; the two sectors that meet are joined *through
    their shared rim vertex*, so the gap between them is covered by one
    triangle instead of a quad. A quad has to be cut along a diagonal, and that
    diagonal is the stray line the artist kept seeing run from a corner across
    the hole.

    Sectors are measured *from the centre of the rim*, not by picking the
    nearest corner: a hole sitting in one corner of the cell is nearer to that
    corner than to any other for every one of its vertices, so a nearest-corner
    split would hand that corner the whole loop and the other three corners
    would get no spoke at all. Angles around the rim's own centre always wrap
    four times, which keeps one sector per corner however the hole sits.

    Returns the triangles and how many had to be turned round, or ``None`` when
    the sectors do not come out as four contiguous arcs - the caller then
    falls back to the ring bridge.
    """
    count = len(rim)
    if count < 4 or len(rect) != 4:
        return None
    rim_uv = uv[np.asarray(rim, dtype=np.int64)]
    corner_uv = uv[np.asarray(rect, dtype=np.int64)]
    hub = rim_uv.mean(axis=0)
    rim_angle = np.arctan2(rim_uv[:, 1] - hub[1], rim_uv[:, 0] - hub[0])
    corner_angle = np.arctan2(corner_uv[:, 1] - hub[1], corner_uv[:, 0] - hub[0])
    delta = np.abs(rim_angle[:, None] - corner_angle[None, :])
    delta = np.minimum(delta, 2 * np.pi - delta)      # the short way round
    owner = np.argmin(delta, axis=1)
    starts = [k for k in range(count) if owner[k] != owner[k - 1]]
    if len(starts) != 4 or sorted(int(owner[k]) for k in starts) != [0, 1, 2, 3]:
        return None                      # a corner owns nothing, or an arc is split
    triangles = []
    for k in range(4):
        begin = starts[k]
        end = starts[(k + 1) % 4]
        corner = rect[int(owner[begin])]
        index = begin
        while (index + 1) % count != end:
            following = (index + 1) % count
            triangles.append((corner, rim[index], rim[following]))
            index = following
        triangles.append((corner, rim[index], rim[end]))
    for k in range(4):
        corner = rect[int(owner[starts[k]])]
        other = rect[int(owner[starts[(k + 1) % 4]])]
        triangles.append((corner, rim[starts[(k + 1) % 4]], other))
    triangles = [t for t in triangles if t[0] != t[1] and t[1] != t[2] and t[0] != t[2]]
    return _orient(triangles, uv)


def _box_border(faces, local, hu, hv, eps):
    """The cut boundary that lies on the sides of the box, as closed loops."""
    pairs = []
    for p, q in _subset_border(faces):
        if abs(abs(local[p, 0]) - hu) <= eps and abs(local[p, 1]) <= hv + eps \
                and abs(abs(local[q, 0]) - hu) <= eps and abs(local[q, 1]) <= hv + eps:
            pairs.append((int(p), int(q)))
        elif abs(abs(local[p, 1]) - hv) <= eps and abs(local[p, 0]) <= hu + eps \
                and abs(abs(local[q, 1]) - hv) <= eps and abs(local[q, 0]) <= hu + eps:
            pairs.append((int(p), int(q)))
    return _loops(pairs)


def _cell_border(quads):
    """The outer outline of a grid of cells, as one closed loop.

    With one hole per cell the cells tile the drawn rectangle, but a cell keeps
    four corners, so the middle line lands on the outline as an extra vertex.
    The collar has to meet the outline exactly - edge for edge - or the seam
    between the two patches shows up as open edges.
    """
    counts = {}
    for quad in quads:
        for k in range(4):
            a, b = int(quad[k]), int(quad[(k + 1) % 4])
            key = (a, b) if a < b else (b, a)
            counts[key] = counts.get(key, 0) + 1
    loops = _loops([edge for edge, used in counts.items() if used == 1])
    return max(loops, key=len) if loops else None


def _frame_fill(collar, rectangle, uv, eps):
    """Fill the collar between the cutting box and the drawn rectangle.

    A single fan from the four corners cannot do this: a collar vertex sits in
    the middle of a box side, far from every corner, so its spoke would run the
    whole length of the band and cross its neighbours. The band is walked as a
    ring instead, least diagonal first, which keeps every triangle inside one
    side of the frame and every spoke straight from the rim to a corner.

    A least-perimeter triangulation of the whole ring would in principle do
    better, but the ring is only simple once it is cut open, and the cut leaves
    the two real edges at the seam uncovered - four open edges for a prettier
    picture. The staircase never breaks the ring.
    """
    out = _bridge(collar, rectangle, uv, flip=False)
    out = [t for t in out if t[0] != t[1] and t[1] != t[2] and t[0] != t[2]]
    return _orient(out, uv)


def _split_rects(rims, uv, hu, hv):
    """Cut the drawn rectangle into one cell per hole, along the widest gap.

    Two holes cannot share one four-corner fan: each needs its own rectangle, and
    the line between them becomes the edge the two cells share - the middle line
    the artist asks for. A cell that still holds more than one hole is cut again,
    so any number of holes works.
    """
    def bounds(rim):
        points = uv[np.asarray(rim, dtype=np.int64)]
        return points.min(axis=0), points.max(axis=0)

    cells = []
    stack = [(-hu, hu, -hv, hv, list(rims))]
    while stack:
        u0, u1, v0, v1, group = stack.pop()
        if len(group) == 1:
            cells.append((u0, u1, v0, v1, group[0]))
            continue
        boxes = [bounds(rim) for rim in group]
        best = None
        for axis in (0, 1):
            order = sorted(range(len(group)),
                           key=lambda i: 0.5 * float(boxes[i][0][axis] + boxes[i][1][axis]))
            reach = float(boxes[order[0]][1][axis])
            for k in range(len(order) - 1):
                reach = max(reach, float(boxes[order[k]][1][axis]))
                start = float(boxes[order[k + 1]][0][axis])
                gap = start - reach
                if best is None or gap > best[0]:
                    best = (gap, axis, order, k, reach, start)
        gap, axis, order, k, reach, start = best
        if gap < -1e-12:
            raise MeshEditError('矩形里的孔洞在投影上互相重叠，无法在中间加中线：请分开框。')
        cut = 0.5 * (reach + start)
        left = [group[i] for i in order[:k + 1]]
        right = [group[i] for i in order[k + 1:]]
        if axis == 0:
            stack.append((u0, cut, v0, v1, left))
            stack.append((cut, u1, v0, v1, right))
        else:
            stack.append((u0, u1, v0, cut, left))
            stack.append((u0, u1, cut, v1, right))
    return cells


def _patch_triangles(rim, rect, uv, flip):
    """Reject degenerate ring triangles, then make the rest wind alike."""
    keep, dropped = [], 0
    for a, b, c in _bridge(rim, rect, uv, flip):
        if a == b or b == c or a == c:
            dropped += 1
            continue
        p, q, r = uv[a], uv[b], uv[c]
        area = (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
        if abs(area) <= 1e-16:
            dropped += 1
            continue
        keep.append((a, b, c))
    keep, flipped = _orient(keep, uv)
    return keep, dropped, flipped


def _resolve_cuts(faces, cuts, uv):
    """Split faces that did not get clipped where their neighbour did.

    Clipping is per triangle, so an untouched triangle can keep a long edge while
    the neighbour next to it was split in two: a tee junction, which shows up as
    a crack in the viewport and as open edges in the export report.
    """
    pending = list(faces)
    settled = []
    guard = 0
    limit = 8 * (len(faces) + len(cuts) + 4)
    while pending:
        guard += 1
        if guard > limit:
            settled.extend(pending)
            break
        face = pending.pop()
        split = False
        for k in range(3):
            a, b, c = face[k], face[(k + 1) % 3], face[(k + 2) % 3]
            points = [m for m in cuts.get((a, b) if a < b else (b, a), ())
                      if m != a and m != b and m not in face]
            if not points:
                continue
            direction = uv[b] - uv[a]
            length = float(direction @ direction)
            if length <= 0:
                continue
            points.sort(key=lambda m: float((uv[m] - uv[a]) @ direction) / length)
            middle = points[0]
            pending.append((a, middle, c))
            pending.append((middle, b, c))
            split = True
            break
        if not split:
            settled.append(face)
    return settled


def _resolve_tee_junctions(faces, cuts, uv):
    """Apply :func:`_resolve_cuts` to the few faces that can be affected.

    Checking every face would be needlessly slow on a dense part, so only faces
    owning a split edge are handed to the splitter.
    """
    if not cuts or not len(faces):
        return faces
    stride = int(faces.max()) + 2
    wanted = np.asarray([min(a, b) * stride + max(a, b) for a, b in cuts], dtype=np.int64)
    edge = np.stack((np.sort(faces[:, [0, 1]], axis=1),
                     np.sort(faces[:, [1, 2]], axis=1),
                     np.sort(faces[:, [2, 0]], axis=1)), axis=1)
    flat = edge[:, :, 0] * stride + edge[:, :, 1]
    dirty = np.isin(flat, wanted).any(axis=1)
    if not dirty.any():
        return faces
    fixed = _resolve_cuts([tuple(int(v) for v in f) for f in faces[dirty]], cuts, uv)
    remainder = np.asarray(fixed, dtype=np.int64).reshape(-1, 3)
    return np.concatenate((faces[~dirty], remainder))


def _wrap_partial(loops, uv, hu, hv, eps, flat_face, tri):
    """Grow the rectangle until a hole the drag only partly covered fits inside.

    Drawing "around a hole" is approximate: a few pixels short and the box cuts
    the rim, which cannot be closed and used to be refused outright. Growing the
    box is what the artist meant. The outer border of the face is never grown to,
    or one small drag near the plate edge would patch the whole plate.
    """
    if not loops:
        return hu, hv, False
    faces = tri[flat_face]
    ax, ay = uv[faces[:, 0], 0], uv[faces[:, 0], 1]
    bx, by = uv[faces[:, 1], 0], uv[faces[:, 1], 1]
    cx, cy = uv[faces[:, 2], 0], uv[faces[:, 2], 1]
    # per-face areas without materialising an (faces, 3, 2) copy
    flat_area = float(np.abs((bx - ax) * (cy - ay) - (cx - ax) * (by - ay)).sum()) / 2
    limit = max(flat_area, 1e-30) * 0.35
    grow_u, grow_v, wrapped = hu, hv, False
    for loop in loops:
        points = uv[np.asarray(loop, dtype=np.int64)]
        strict = (np.abs(points[:, 0]) < hu - eps) & (np.abs(points[:, 1]) < hv - eps)
        if strict.all():
            continue                      # already a proper hole inside the box
        touched = (np.abs(points[:, 0]) <= hu + eps) & (np.abs(points[:, 1]) <= hv + eps)
        if not touched.any():
            continue                      # untouched border, nothing to wrap
        if abs(_signed_area(loop, uv)) > limit:
            continue                      # the outside of the face, not a hole
        grow_u = max(grow_u, float(np.abs(points[:, 0]).max()))
        grow_v = max(grow_v, float(np.abs(points[:, 1]).max()))
        wrapped = True
    if not wrapped:
        return hu, hv, False
    margin = max(4 * eps, 0.02 * max(grow_u, grow_v))
    return grow_u + margin, grow_v + margin, True


def _rim_points(spec, count):
    """How many vertices the hole rim keeps: the artist's number, or a sane one.

    Four corners can cover a hole of a dozen points cleanly; eighty is a spider
    web. The default keeps the hole round enough to read as a hole while cutting
    the ring down to something a modeller would have drawn by hand.
    """
    wanted = spec.get('rim_points')
    if wanted:
        return max(4, min(int(count), int(wanted)))
    if count <= 24:
        return count
    return max(12, min(48, 4 * int(round(count / 16.0))))

def rect_patch(pos, tri, spec):
    """Wrap a hole in a rectangle and connect the rim to the rectangle corners.

    Everything between the rim and the rectangle is removed and refilled with a
    radial patch, so the hole keeps a clean quad-ish ring instead of the stray
    triangles the mesher left behind. Triangles under the patch *behind* the
    hole (a drilled wall) are kept, which keeps the part watertight.
    """
    frame = _Frame(spec)
    band = abs(float(spec.get('thickness', 1e-3)))
    uv, height = frame.project(pos)
    hu, hv, eps = frame.hu, frame.hv, frame.tolerance

    flat = np.abs(height) <= band + eps
    # Being inside the band is not enough: on a dense mesh the first ring of the
    # drilled wall also sits within the band, and flattening it would eat the
    # hole. Only faces that actually follow the plane may be cut. Normals are
    # computed for the in-band subset only: a million-triangle part would need
    # hundreds of megabytes for the whole sheet.
    flat_face = flat[tri].all(axis=1)
    candidate = np.flatnonzero(flat_face)
    if len(candidate):
        alignment = np.abs(_face_normals(pos, tri[candidate]) @ frame.normal)
        flat_face[candidate] = alignment >= _FLAT_COSINE
    # --- the rim: border of the flat surface that lies strictly inside the box
    border_loops = []
    if flat_face.any():
        border_loops = _loops([(int(a), int(b)) for a, b in _subset_border(tri[flat_face])])
    hu, hv, wrapped = _wrap_partial(border_loops, uv, hu, hv, eps, flat_face, tri)
    inside_vertex = (np.abs(uv[:, 0]) <= hu + eps) & (np.abs(uv[:, 1]) <= hv + eps)
    inner_vertex = (np.abs(uv[:, 0]) < hu - eps) & (np.abs(uv[:, 1]) < hv - eps)

    rim_pairs = []
    clipped_hole = False
    if border_loops:
        for loop in border_loops:
            spots = [bool(inner_vertex[v]) for v in loop]
            if all(spots):
                rim_pairs.extend((loop[k], loop[(k + 1) % len(loop)]) for k in range(len(loop)))
            elif any(spots):
                # The box cuts through the rim, so the patch could not close.
                clipped_hole = True
    rims = [loop for loop in _loops(rim_pairs) if len(loop) >= 3]

    # --- two rectangles
    #
    # The one the artist drew keeps *four* corners, so every line inside it can
    # reach one of them. A slightly larger box is what actually cuts the old cap:
    # cutting at the drawn rectangle would leave a vertex wherever an old edge
    # met it, and each of those vertices needs a triangle of its own, which turns
    # the ring into a comb. The thin collar between the two boxes absorbs the old
    # triangulation instead.
    if clipped_hole:
        raise MeshEditError('矩形只包住了孔洞的一部分：请把孔洞整个框进矩形。')
    pad = max(0.12 * min(hu, hv), 4.0 * eps)
    hu_clip, hv_clip = hu + pad, hv + pad

    a, b, c = tri[:, 0], tri[:, 1], tri[:, 2]
    low_u = np.minimum(np.minimum(uv[a, 0], uv[b, 0]), uv[c, 0])
    high_u = np.maximum(np.maximum(uv[a, 0], uv[b, 0]), uv[c, 0])
    low_v = np.minimum(np.minimum(uv[a, 1], uv[b, 1]), uv[c, 1])
    high_v = np.maximum(np.maximum(uv[a, 1], uv[b, 1]), uv[c, 1])
    touches = ((high_u >= -hu_clip - eps) & (low_u <= hu_clip + eps)
               & (high_v >= -hv_clip - eps) & (low_v <= hv_clip + eps))
    dirty = flat_face & touches
    inside_clip = (np.abs(uv[:, 0]) <= hu_clip + eps) & (np.abs(uv[:, 1]) <= hv_clip + eps)
    replaced = 0
    crossing = 0
    planes = ((0, hu_clip, 1), (0, -hu_clip, -1), (1, hv_clip, 1), (1, -hv_clip, -1))
    # Everything far from the box is copied in one vectorised step; only the
    # faces the box actually crosses go through the Python clipper.
    untouched = tri[~dirty]
    moved = np.flatnonzero(dirty)
    pool = _Pool(pos, frame, np.unique(tri[dirty]) if len(moved) else np.empty(0, dtype=np.int64))
    cut_faces = []
    for index in moved.tolist():
        face = tuple(int(v) for v in tri[index])
        replaced += 1
        if inside_clip[list(face)].all():
            continue
        crossing += 1
        pieces, outside = [face], []
        for axis, limit, sign in planes:
            remaining = []
            for poly in pieces:
                values = {v: sign * (limit - float(pool.uv_of(v)[axis])) for v in poly}
                above, below = _clip(poly, values, pool)
                if len(above) >= 3:
                    remaining.append(above)
                if len(below) >= 3:
                    outside.append(below)
            pieces = remaining
        for poly in outside:
            _fan(cut_faces, poly)

    # --- the cut boundary along the larger box, used by the collar
    local = pool.coordinates()
    cut = (np.concatenate((untouched, np.asarray(cut_faces, dtype=np.int64).reshape(-1, 3)))
           if cut_faces else untouched)
    cut = cut[(cut[:, 0] != cut[:, 1]) & (cut[:, 1] != cut[:, 2]) & (cut[:, 0] != cut[:, 2])]
    cut = _resolve_tee_junctions(cut, pool.cuts, local)
    collars = _box_border(cut, local, hu_clip, hv_clip, eps)
    if len(collars) != 1:
        raise MeshEditError('矩形没有完整落在同一片面上：请把矩形整个放在网格内部。')

    # The outer rim of the collar is the cut box, and every point on it is a
    # place where the part's own edges happened to meet the box. It is left
    # exactly as cut: those points are corners of triangles that cross the box,
    # so merging any pair folds such a triangle flat, the face is dropped and the
    # rim springs a leak ("矩形没有完整落在同一片面上"). The band's lines are
    # straightened by the fill instead - see _frame_fill.
    dropped = 0
    flipped = 0
    collar = _ccw(collars[0], local)

    # --- thin both rings
    #
    # A drilled hole carries a vertex every few degrees, and the ring inherited
    # every one of them: eighty-odd spokes, with a long one at each axis where
    # the sectors meet. Collapsing most of them is what the artist asked for
    # ("把孔本身的点数降下来"), and it is also what lets four corners cover the
    # hole without leaving a stray line. Only the faces *behind* the rim are
    # re-pointed, so the part stays closed; the wall of the hole turns from quads
    # into a triangle strip of the same outline.
    local = pool.coordinates()
    rim_before = [len(rim) for rim in rims]
    rim_doomed = {}
    for rim in rims:
        rim_doomed.update(_safe_thin(rim, local, _rim_points(spec, len(rim)), pool.pos, cut))
    if rim_doomed:
        cut, lost = _collapse_faces(cut, rim_doomed)
        dropped += lost
        rims = [[int(v) for v in rim if int(v) not in rim_doomed] for rim in rims]
    local = pool.coordinates()

    # --- the drawn rectangle itself: four corners, and only four
    corners = [pool.add(frame.corner(-hu, -hv)), pool.add(frame.corner(hu, -hv)),
               pool.add(frame.corner(hu, hv)), pool.add(frame.corner(-hu, hv))]
    local = pool.coordinates()
    rectangle = _ccw(corners, local)

    face_normals = _face_normals(pos, tri[flat_face])
    facing = float(np.mean(face_normals @ frame.normal))

    # --- one cell per hole, each fanned out to its own four corners
    patch = []
    cells = _split_rects(rims, local, hu, hv) if rims else []
    quads = []
    for u0, u1, v0, v1, rim in cells:
        quad = [pool.add(frame.corner(u0, v0)), pool.add(frame.corner(u1, v0)),
                pool.add(frame.corner(u1, v1)), pool.add(frame.corner(u0, v1))]
        local = pool.coordinates()
        cell = _ccw(quad, local)
        quads.append(quad)
        loop = _ccw(rim, local)
        fan = _corner_fan(loop, cell, local)
        if fan is None:
            # the hole sits so far off centre that one corner owns nothing
            ring, lost, turned = _patch_triangles(loop, cell, local, flip=False)
            dropped += lost
            flipped += turned
        else:
            ring, turned = fan
            flipped += turned
        patch.extend(ring)

    # --- the collar outside the rectangle, wrapped round the cells' outline
    outline = _cell_border(quads) if quads else None
    inner = _ccw(outline, local) if outline else rectangle
    ring, turned = _frame_fill(collar, inner, local, eps)
    flipped += turned
    outer_faces = len(ring)
    patch.extend(ring)

    # Both sides of one planar patch must wind alike, and the patch has to face
    # the way the surface around it does - a patch wound backwards renders as a
    # black hole.
    patch, turned = _orient(patch, local)
    flipped += turned
    if facing < 0:
        patch = [(a, c, b) for a, b, c in patch]

    result = cut if not patch else np.concatenate((cut, np.asarray(patch, dtype=np.int64).reshape(-1, 3)))
    if not len(result):
        raise MeshEditError('编辑后没有任何三角形。')
    result = result[(result[:, 0] != result[:, 1]) & (result[:, 1] != result[:, 2])
                    & (result[:, 0] != result[:, 2])]
    vertex = np.asarray(pool.pos, dtype=float)
    vertex, result = _compact(vertex, result)
    return vertex, result, {'holes': len(rims),
                            'rim_points_before': max(rim_before) if rim_before else 0,
                            'rim_points': [int(len(rim)) for rim in rims],
                            'hole_vertices': 0 if not rims else len(rims[0]),
                            'rect_vertices': len(rectangle),
                            'rectangles': len(cells),
                            'gap_vertices': len(collar),
                            'removed_faces': replaced,
                            'crossing_faces': crossing,
                            'patch_faces': len(patch),
                            'outer_faces': outer_faces,
                            'inner_faces': len(patch) - outer_faces,
                            'dropped_faces': dropped,
                            'flipped_faces': flipped,
                            'wrapped': bool(wrapped),
                            'half': [float(hu), float(hv)]}


# CAD hints carry triangle ranges and vertex-index pairs of the mesher's own
# output. Any surgery renumbers or removes triangles, so keeping them would
# misdescribe the mesh (and FBX export validates seam indices against positions).
STALE_EXTRAS = ('forgebridgeCadRuns', 'forgebridgeCadSeams', 'forgebridgeCadParameters',
                'forgebridgeCadFallback')


def _edited_extras(extras):
    kept = dict(extras)
    for key in STALE_EXTRAS:
        kept.pop(key, None)
    return kept


def _remember_rects(previous, spec):
    """Keep every patched rectangle so ``ngons`` can leave those faces alone.

    The polygons ``rect_patch`` writes sit on the same plane as the face around
    them, so the n-gon reconstruction would merge them straight back into one
    big face and the retopology would disappear. Storing the rectangle planes
    (not vertex indices) survives welding, renumbering and later edits.
    """
    kept = []
    for item in previous or ():
        if isinstance(item, dict):
            kept.append(item)
    try:
        origin = [float(v) for v in spec['origin']]
        normal = [float(v) for v in spec['normal']]
        u_axis = [float(v) for v in spec['u']]
        half = [abs(float(v)) for v in spec['half']]
        thickness = abs(float(spec.get('thickness', 0.0)))
    except (KeyError, TypeError, ValueError):
        return kept[-64:]
    if len(origin) != 3 or len(normal) != 3 or len(u_axis) != 3 or len(half) != 2:
        return kept[-64:]
    if min(half) <= 0:
        return kept[-64:]
    kept.append({'origin': origin, 'normal': normal, 'u': u_axis,
                 'half': half, 'thickness': thickness})
    return kept[-64:]


def edit_part(path, ops, out=None):
    """Apply ``delete_vertices`` / ``delete_edges`` / ``delete_crossing_edges`` / ``rect_patch``."""
    if not ops:
        raise MeshEditError('没有编辑操作。')
    pos, tri, material, extras, name = read_part(path)
    before_open, before_nonmanifold = _boundary(tri)
    pos, tri = _weld(pos, tri)
    removed_faces = 0
    touched = 0
    kept = 0
    if ops.get('delete_vertices'):
        ids = [int(i) for i in ops['delete_vertices']]
        if min(ids) < 0 or max(ids) >= len(pos):
            raise MeshEditError('顶点编号超出范围。')
        pos, tri, removed = delete_vertices(pos, tri, ids)
        removed_faces += removed
        touched += len(ids)
    if ops.get('delete_edges'):
        pos, tri, removed, skipped = delete_edges(pos, tri, ops['delete_edges'])
        removed_faces += removed
        kept += skipped
        touched += 1
    crossing = None
    if ops.get('delete_crossing_edges'):
        crossing, all_edges = _crossing_edges(pos, tri, ops['delete_crossing_edges'])
        pos, tri, removed, skipped = delete_edges(pos, tri, crossing)
        removed_faces += removed
        kept += skipped
        touched += len(crossing)
    if ops.get('delete_crossing_screen'):
        crossing, all_edges = _screen_edges(pos, tri, ops['delete_crossing_screen'])
        pos, tri, removed, skipped = delete_edges(pos, tri, crossing)
        removed_faces += removed
        kept += skipped
        touched += len(crossing)
    patch = None
    if ops.get('rect_patch'):
        pos, tri, patch = rect_patch(pos, tri, ops['rect_patch'])
        removed_faces += patch['removed_faces']
        touched += patch['rect_vertices']
    if not len(tri):
        raise MeshEditError('编辑后没有任何三角形。')
    open_edges, nonmanifold = _boundary(tri)
    positions, normals, indices = _split_normals(pos, tri)
    extras = _edited_extras(extras)
    extras['forgebridgeEdit'] = {'removed_faces': removed_faces,
                                 'remaining_faces': int(len(tri)),
                                 'crossing_edges': 0 if crossing is None else int(len(crossing)),
                                 'kept_edges': int(kept),
                                 'open_edges_before': before_open, 'open_edges_after': open_edges}
    if patch:
        extras['forgebridgeEdit'].update(patch)
    if ops.get('rect_patch'):
        # Remember the rectangle that was actually used. When the drag only
        # covered part of the hole the box grew, and the stored plane has to be
        # the grown one or the n-gon rebuild would merge the ring away again.
        effective = dict(ops['rect_patch'])
        if patch and patch.get('half'):
            effective['half'] = patch['half']
        extras['forgebridgeEditRects'] = _remember_rects(
            extras.get('forgebridgeEditRects'), effective)
    destination = Path(out) if out else Path(path)
    _write_glb(destination, positions, normals, indices.ravel(), material, extras, name)
    report = {'path': str(destination), 'removed_faces': removed_faces,
              'faces': int(len(tri)), 'vertices': int(len(positions)),
              'open_edges_before': before_open, 'open_edges_after': open_edges,
              'nonmanifold_edges': nonmanifold, 'kept_edges': int(kept),
              'crossing_edges': 0 if crossing is None else int(len(crossing))}
    if patch:
        report.update(patch)
    return report


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description='手工编辑部件网格（删点 / 删线 / 矩形包孔洞补面）')
    parser.add_argument('input')
    parser.add_argument('--request', required=True, help='JSON：{"delete_vertices":[...]} 等')
    parser.add_argument('--out')
    args = parser.parse_args(argv)
    ops = json.loads(Path(args.request).read_text(encoding='utf-8'))
    report = edit_part(args.input, ops, args.out)
    print(json.dumps(report, ensure_ascii=False))


if __name__ == '__main__':
    main()
