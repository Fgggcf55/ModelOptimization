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


def edit_part(path, ops, out=None):
    """Apply ``delete_vertices`` / ``delete_edges`` / ``delete_crossing_edges``."""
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
    destination = Path(out) if out else Path(path)
    _write_glb(destination, positions, normals, indices.ravel(), material, extras, name)
    report = {'path': str(destination), 'removed_faces': removed_faces,
              'faces': int(len(tri)), 'vertices': int(len(positions)),
              'open_edges_before': before_open, 'open_edges_after': open_edges,
              'nonmanifold_edges': nonmanifold, 'kept_edges': int(kept),
              'crossing_edges': 0 if crossing is None else int(len(crossing))}
    return report


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description='手工编辑部件网格（删点 / 删线）')
    parser.add_argument('input')
    parser.add_argument('--request', required=True, help='JSON：{"delete_vertices":[...]} 等')
    parser.add_argument('--out')
    args = parser.parse_args(argv)
    ops = json.loads(Path(args.request).read_text(encoding='utf-8'))
    report = edit_part(args.input, ops, args.out)
    print(json.dumps(report, ensure_ascii=False))


if __name__ == '__main__':
    main()
