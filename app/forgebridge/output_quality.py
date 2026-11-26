"""Bounded, read-only checks on the actual decoded output mesh.

Exact degeneracy is tested on decoded FLOAT32 POSITION coordinates in mesh-local
space, before approximate world transforms. No welding, deletion or repair is
performed. Geometric findings are warnings by default; malformed or unsupported
geometry prevents a successful structure guard. This is not a CAD coverage proof.
"""
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import time

import numpy as np

_COMPONENTS = {5120: 'i1', 5121: 'u1', 5122: '<i2', 5123: '<u2', 5125: '<u4', 5126: '<f4'}
_WIDTHS = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}
_COUNT_KEYS = ('triangles', 'exact_zero_area_triangles', 'collapsed_edge_triangles',
               'near_zero_positive_area_triangles', 'positive_area_triangles',
               'positive_min_angle_lt_0_1_deg', 'positive_min_angle_lt_1_deg',
               'positive_min_angle_lt_5_deg', 'positive_min_angle_lt_10_deg',
               'min_angle_lt_1_deg', 'min_angle_lt_5_deg', 'min_angle_lt_10_deg')


def _integer(value, name, minimum=0):
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(name + ' must be an integer >= ' + str(minimum))
    return value


def _item(items, index, name):
    index = _integer(index, name)
    if not isinstance(items, list) or index >= len(items):
        raise ValueError(name + ' is out of range')
    return items[index]


def _decode(scene, index, semantic):
    """Validate each accessor's own view, not just the enclosing BIN chunk."""
    data = scene.data
    a = _item(data.get('accessors', []), index, 'accessor index')
    if 'sparse' in a:
        raise ValueError('sparse accessor is unsupported by this output audit')
    v = _item(data.get('bufferViews', []), a.get('bufferView'), 'bufferView index')
    if 'EXT_meshopt_compression' in v.get('extensions', {}):
        raise ValueError('compressed bufferView is unsupported by this output audit')
    buffer_index = _integer(v.get('buffer', 0), 'buffer index')
    if buffer_index != 0:
        raise ValueError('only embedded GLB buffer 0 is supported')
    buffer = _item(data.get('buffers', []), buffer_index, 'buffer index')
    if 'uri' in buffer:
        raise ValueError('external/data URI buffers are unsupported by this output audit')
    buffer_length = _integer(buffer.get('byteLength'), 'buffer byteLength')
    if buffer_length > scene.binary_size:
        raise ValueError('declared buffer exceeds BIN chunk')
    view_start = _integer(v.get('byteOffset', 0), 'bufferView byteOffset')
    view_length = _integer(v.get('byteLength'), 'bufferView byteLength')
    if view_start + view_length > buffer_length:
        raise ValueError('bufferView exceeds declared buffer')
    component = a.get('componentType')
    if component not in _COMPONENTS:
        raise ValueError('unsupported accessor componentType')
    if a.get('type') not in _WIDTHS:
        raise ValueError('unsupported accessor type (matrix attributes are not audited)')
    if semantic in ('POSITION', 'NORMAL'):
        if component != 5126 or a['type'] != 'VEC3' or a.get('normalized', False):
            raise ValueError(semantic + ' must be unnormalized FLOAT VEC3')
    if semantic == 'indices':
        if component not in (5121, 5123, 5125) or a['type'] != 'SCALAR' or a.get('normalized', False):
            raise ValueError('indices must be unnormalized unsigned SCALAR')
        if 'byteStride' in v:
            raise ValueError('indices bufferView must not have byteStride')
    dtype = np.dtype(_COMPONENTS[component])
    count = _integer(a.get('count'), 'accessor count', 1)
    width = _WIDTHS[a['type']]
    offset = _integer(a.get('byteOffset', 0), 'accessor byteOffset')
    stride = _integer(v.get('byteStride', width * dtype.itemsize), 'byteStride', 1)
    if 'byteStride' in v and (stride < 4 or stride > 252 or stride % 4):
        raise ValueError('vertex byteStride must be a multiple of 4 in [4, 252]')
    if stride < width * dtype.itemsize or stride % dtype.itemsize:
        raise ValueError('invalid accessor stride')
    if offset % dtype.itemsize or (view_start + offset) % dtype.itemsize:
        raise ValueError('misaligned accessor')
    if semantic in ('POSITION', 'NORMAL') and (offset % 4 or stride % 4):
        raise ValueError('vertex accessor must be aligned to 4 bytes')
    end = offset + (count - 1) * stride + width * dtype.itemsize
    if end > view_length:
        raise ValueError('accessor exceeds its bufferView')
    # This view is consumed within _audit_primitive and never escapes the mmap.
    return scene.accessor(index), a


def _exact_cross(points):
    """Cross product as exact integers / a common power-of-two denominator²."""
    ratios = [float(v).as_integer_ratio() for v in points.ravel()]
    denominator = max(d for _, d in ratios)
    q = [n * (denominator // d) for n, d in ratios]
    u = [q[i + 3] - q[i] for i in range(3)]
    v = [q[i + 6] - q[i] for i in range(3)]
    cross = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]]
    return cross, denominator


def triangle_metrics(points):
    """Metrics for finite triangles decoded from float32 POSITION data.

    A conservative forward-error filter certifies a nonzero cross component.
    All uncertain triangles use exact integer arithmetic on binary rationals,
    including positive-area triangles obscured by float64 cancellation. FLOAT32
    exponent limits keep the float64 filter away from overflow and underflow.
    """
    p = np.asarray(points, dtype=np.float64)
    if p.ndim != 3 or p.shape[1:] != (3, 3) or not np.isfinite(p).all():
        raise ValueError('expected finite (n, 3, 3) decoded float32 coordinates')
    if np.any(np.abs(p) > np.finfo(np.float32).max) or np.any(p != p.astype(np.float32).astype(np.float64)):
        raise ValueError('triangle_metrics requires exactly representable float32 coordinates')
    u = p[:, 1] - p[:, 0]
    v = p[:, 2] - p[:, 0]
    w = p[:, 2] - p[:, 1]
    cross = np.cross(u, v)
    permanent = np.abs(u[:, [1, 2, 0]] * v[:, [2, 0, 1]]) + np.abs(u[:, [2, 0, 1]] * v[:, [1, 2, 0]])
    uncertain = np.flatnonzero(np.all(np.abs(cross) <= 16 * np.finfo(float).eps * permanent, axis=1))
    exact_zero = np.zeros(len(p), dtype=bool)
    for i in uncertain:
        exact, denominator = _exact_cross(p[i])
        exact_zero[i] = not any(exact)
        cross[i] = [float(c) / (denominator * denominator) for c in exact]
    lengths = np.stack([np.hypot.reduce(edge, axis=1) for edge in (u, v, w)], axis=1)
    scale = lengths.max(axis=1)
    positive_scale = scale > 0
    un = np.divide(u, scale[:, None], out=np.zeros_like(u), where=positive_scale[:, None])
    vn = np.divide(v, scale[:, None], out=np.zeros_like(v), where=positive_scale[:, None])
    wn = np.divide(w, scale[:, None], out=np.zeros_like(w), where=positive_scale[:, None])
    scaled_cross = np.divide(cross, scale[:, None], out=np.zeros_like(cross), where=positive_scale[:, None])
    scaled_cross = np.divide(scaled_cross, scale[:, None], out=np.zeros_like(cross), where=positive_scale[:, None])
    relative_twice_area = np.hypot.reduce(scaled_cross, axis=1)
    dots = np.stack([np.einsum('ij,ij->i', un, vn), np.einsum('ij,ij->i', -un, wn), np.einsum('ij,ij->i', -vn, -wn)], axis=1)
    min_angle = np.degrees(np.arctan2(relative_twice_area[:, None], dots)).min(axis=1)
    return {'exact_zero': exact_zero, 'collapsed_edge': (lengths == 0).any(axis=1),
            'relative_twice_area': relative_twice_area, 'min_angle_deg': min_angle,
            'area_local_m2': np.hypot.reduce(cross, axis=1) * .5,
            'exact_fallback_triangles': len(uncertain)}


def _empty_counts():
    return {key: 0 for key in _COUNT_KEYS}


def _audit_primitive(scene, primitive, mesh_index, primitive_index, chunk_size, near_zero, detail_limit):
    row = {'mesh': mesh_index, 'primitive': primitive_index, 'vertices': 0,
           'counts': _empty_counts(), 'errors': [], 'warnings': [], 'exact_zero_details': [],
           'exact_zero_details_truncated': False, 'exact_fallback_triangles': 0,
           'minimum_angle_deg': None, 'minimum_positive_angle_deg': None,
           'minimum_positive_relative_twice_area': None, 'normals': {}}
    try:
        if primitive.get('mode', 4) != 4:
            raise ValueError('unsupported primitive mode: only TRIANGLES is audited')
        if 'targets' in primitive:
            raise ValueError('morph targets are unsupported by this output audit')
        if 'KHR_draco_mesh_compression' in primitive.get('extensions', {}):
            raise ValueError('Draco geometry is unsupported by this output audit')
        attrs = primitive.get('attributes', {})
        if 'POSITION' not in attrs:
            raise ValueError('primitive has no POSITION attribute')
        positions, _ = _decode(scene, attrs['POSITION'], 'POSITION')
        row['vertices'] = len(positions)
        if not np.isfinite(positions).all():
            raise ValueError('POSITION contains nonfinite coordinates')
        for semantic, accessor_index in attrs.items():
            values, _ = _decode(scene, accessor_index, semantic)
            if len(values) != len(positions):
                raise ValueError(semantic + ' count does not match POSITION')
            if values.dtype.kind == 'f' and not np.isfinite(values).all():
                raise ValueError(semantic + ' contains nonfinite values')
            if semantic == 'NORMAL':
                length = np.hypot.reduce(values.astype(np.float64), axis=1)
                row['normals'] = {'missing': False, 'zero_length': int(np.count_nonzero(length == 0)),
                                  'nonunit_gt_0_001': int(np.count_nonzero(np.abs(length - 1) > .001))}
                if row['normals']['zero_length'] or row['normals']['nonunit_gt_0_001']:
                    row['warnings'].append('normal vectors include zero-length or non-unit values')
        if 'NORMAL' not in attrs:
            row['normals'] = {'missing': True}
            row['warnings'].append('NORMAL attribute is absent; viewer-generated normals were not verified')
        indices = None
        if 'indices' in primitive:
            values, accessor = _decode(scene, primitive['indices'], 'indices')
            indices = values.reshape(-1)
            count = len(indices)
            if int(indices.max()) >= len(positions):
                raise ValueError('triangle index exceeds POSITION count')
            if np.any(indices == np.iinfo(indices.dtype).max):
                raise ValueError('indices contain forbidden primitive-restart value')
        else:
            count = len(positions)
        if count % 3:
            raise ValueError('TRIANGLES index/vertex count is not divisible by 3')
        triangle_count = count // 3
        for start in range(0, triangle_count, chunk_size):
            end = min(start + chunk_size, triangle_count)
            tri = (indices[start * 3:end * 3].astype(np.int64) if indices is not None else np.arange(start * 3, end * 3)).reshape(-1, 3)
            points = positions[tri].astype(np.float64)
            metrics = triangle_metrics(points)
            zero = metrics['exact_zero']; positive = ~zero
            counts = row['counts']
            counts['triangles'] += len(tri)
            counts['exact_zero_area_triangles'] += int(zero.sum())
            counts['positive_area_triangles'] += int(positive.sum())
            counts['positive_min_angle_lt_0_1_deg'] += int(np.count_nonzero(positive & (metrics['min_angle_deg'] < .1)))
            counts['collapsed_edge_triangles'] += int(metrics['collapsed_edge'].sum())
            counts['near_zero_positive_area_triangles'] += int(np.count_nonzero(positive & (metrics['relative_twice_area'] <= near_zero)))
            for threshold in (1, 5, 10):
                counts['min_angle_lt_' + str(threshold) + '_deg'] += int(np.count_nonzero(metrics['min_angle_deg'] < threshold))
                counts['positive_min_angle_lt_' + str(threshold) + '_deg'] += int(np.count_nonzero(positive & (metrics['min_angle_deg'] < threshold)))
            row['exact_fallback_triangles'] += metrics['exact_fallback_triangles']
            for key, values in [('minimum_angle_deg', metrics['min_angle_deg']),
                                ('minimum_positive_angle_deg', metrics['min_angle_deg'][positive]),
                                ('minimum_positive_relative_twice_area', metrics['relative_twice_area'][positive])]:
                if len(values):
                    value = float(values.min())
                    row[key] = value if row[key] is None else min(value, row[key])
            for i in np.flatnonzero(zero):
                if len(row['exact_zero_details']) >= detail_limit:
                    row['exact_zero_details_truncated'] = True
                    break
                row['exact_zero_details'].append({'triangle': start + int(i), 'indices': tri[i].tolist(),
                                                  'positions_local_m': points[i].tolist(),
                                                  'collapsed_edge': bool(metrics['collapsed_edge'][i])})
        if row['counts']['exact_zero_area_triangles']:
            row['warnings'].append('exact zero-area triangles exist in decoded float32 output')
        if row['counts']['near_zero_positive_area_triangles']:
            row['warnings'].append('positive-area triangles are near-degenerate at the declared relative threshold')
        if row['counts']['min_angle_lt_1_deg']:
            row['warnings'].append('minimum-angle < 1 degree triangles exist; this alone does not prove a geometric defect')
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, OverflowError) as exc:
        row['errors'].append(str(exc))
    return row


def audit(scene_or_path, *, chunk_size=65536, near_zero_relative=1e-12, detail_limit=256):
    """Return a JSON-safe audit; path and an already-open glb.Scene are accepted.

    Unique mesh definitions are inspected once; instance counts refer to the
    active scene. Exact degeneracy is mesh-local. Singular transforms are listed
    separately; this function does not claim world-space exact rational metrics.
    """
    _integer(chunk_size, 'chunk_size', 1); _integer(detail_limit, 'detail_limit')
    if not math.isfinite(near_zero_relative) or not 0 <= near_zero_relative < 1:
        raise ValueError('near_zero_relative must be finite and in [0, 1)')
    started = time.perf_counter()
    owns_scene = isinstance(scene_or_path, (str, Path))
    scene = None
    report = {'schema': 'forgebridge-output-quality-v1', 'complete': False, 'structure_valid': False,
              'geometry_status': 'not_audited', 'source': None, 'sha256': None,
              'audit_module_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              'numpy_version': np.__version__,
              'near_zero_relative_threshold': near_zero_relative, 'unique_mesh_counts': _empty_counts(),
              'active_instance_counts': _empty_counts(), 'primitives': [], 'errors': [], 'warnings': [],
              'definitions': {'exact_zero': 'Exact rational cross product of decoded float32 mesh-local coordinates; no area epsilon.',
                              'near_zero': 'Positive exact area with 2*area / longest_edge^2 <= declared threshold.',
                              'angles': 'Minimum interior angle, in degrees; skinny counts include exact zero-area triangles.',
                              'counting': 'Unique mesh definitions and active-scene instances are separate; seams are never welded.'},
              'limitations': ['No CAD trimmed-domain coverage, Hausdorff distance, holes or topology proof.',
                              'Hard-edge, UV and material seams may intentionally use separate vertices.',
                              'Exact local degeneracy does not measure errors introduced by renderer world-transform precision.',
                              'Long thin triangles alone do not establish a faulty surface or editable quad topology.']}
    try:
        if owns_scene:
            from .glb import Scene
            # Keep ownership even when Scene.__init__ rejects malformed input so
            # its partially opened mmap/file is closed on every failure path.
            scene = Scene.__new__(Scene)
            Scene.__init__(scene, scene_or_path)
        else:
            scene = scene_or_path
        report['source'] = str(scene.path.resolve())
        h = hashlib.sha256()
        for start in range(0, len(scene._buffer), 4 * 1024 * 1024):
            h.update(scene._buffer[start:start + 4 * 1024 * 1024])
        report['sha256'] = h.hexdigest()
        if scene.data.get('skins'):
            report['errors'].append('skinned geometry is unsupported by this output audit')
        if scene.data.get('animations'):
            report['errors'].append('animated geometry is unsupported by this output audit')
        meshes = scene.data.get('meshes', [])
        instances = Counter(); mesh_nodes = {}; singular_nodes = []
        try:
            # Validate indices before Scene.walk: Python negative indices are valid
            # lookups but invalid glTF references.
            if len(set(scene.roots)) != len(scene.roots):
                raise ValueError('duplicate active-scene root node')
            for root in scene.roots:
                _item(scene.nodes, root, 'root node')
            parent_counts = Counter()
            for node in scene.nodes:
                if 'mesh' in node: _item(meshes, node['mesh'], 'mesh index')
                for child in node.get('children', []):
                    _item(scene.nodes, child, 'child node')
                    parent_counts[child] += 1
                    if parent_counts[child] > 1:
                        raise ValueError('node has multiple parents or a duplicate child reference')
            if any(parent_counts[root] for root in scene.roots):
                raise ValueError('active-scene root is also a child (cycle or invalid hierarchy)')
            paths = {}
            for node_index, parent, world in scene.walk():
                node = scene.nodes[node_index]
                if not np.isfinite(world).all(): raise ValueError('nonfinite node transform')
                if not np.allclose(world[3], [0, 0, 0, 1], rtol=0, atol=1e-12):
                    raise ValueError('node transform is not affine')
                paths[node_index] = paths.get(parent, []) + [node.get('name', str(node_index))]
                if np.linalg.matrix_rank(world[:3, :3]) < 3:
                    singular_nodes.append(node_index)
                if 'mesh' in node:
                    mi = node['mesh']; instances[mi] += 1
                    mesh_nodes.setdefault(mi, []).append({'node': node_index, 'name': node.get('name', str(node_index)), 'path': paths[node_index]})
        except (ValueError, KeyError, IndexError, TypeError, AttributeError, RecursionError, np.linalg.LinAlgError) as exc:
            report['errors'].append('scene hierarchy: ' + str(exc))
        report['mesh_definitions'] = len(meshes)
        report['active_mesh_instances'] = sum(instances.values())
        report['singular_or_numerically_rank_deficient_nodes'] = singular_nodes
        if singular_nodes:
            report['warnings'].append('singular or numerically rank-deficient node transforms exist; instance geometry may collapse')
        for mesh_index, mesh in enumerate(meshes):
            for primitive_index, primitive in enumerate(mesh.get('primitives', [])):
                row = _audit_primitive(scene, primitive, mesh_index, primitive_index, chunk_size, near_zero_relative, detail_limit)
                row['active_instances'] = instances[mesh_index]
                if row['exact_zero_details'] or row['errors']:
                    row['nodes'] = mesh_nodes.get(mesh_index, [])
                report['primitives'].append(row)
                for key in _COUNT_KEYS:
                    report['unique_mesh_counts'][key] += row['counts'][key]
                    report['active_instance_counts'][key] += row['counts'][key] * instances[mesh_index]
                for error in row['errors']:
                    report['errors'].append('mesh %d primitive %d: %s' % (mesh_index, primitive_index, error))
        if not report['active_instance_counts']['triangles']:
            report['errors'].append('active scene has no audited triangles')
        report['structure_valid'] = not report['errors']
        report['complete'] = report['structure_valid']
        report['geometry_status'] = ('incomplete' if report['errors'] else 'findings' if singular_nodes or any(r['warnings'] for r in report['primitives']) else 'no_findings_within_audit_scope')
        if report['unique_mesh_counts']['exact_zero_area_triangles']:
            report['warnings'].append('exact zero-area output triangles require source/export investigation; no automatic deletion was performed')
    except (ValueError, OSError, KeyError, IndexError, TypeError, AttributeError, OverflowError) as exc:
        report['errors'].append('output audit could not complete: ' + str(exc))
    finally:
        if owns_scene and scene is not None:
            scene.close()
    report['elapsed_seconds'] = time.perf_counter() - started
    return report


def save_report(report, path):
    """Save exactly the supplied report; callers control the evidence location."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
    return path


def require_valid_structure(report):
    if not report.get('structure_valid') or not report.get('complete'):
        raise ValueError('导出网格结构校验失败：' + '; '.join(report.get('errors', ['audit incomplete']))[:1200])
    return report


def require_acceptable(report, *, strict_geometry=False):
    require_valid_structure(report)
    if strict_geometry and (report['unique_mesh_counts']['exact_zero_area_triangles'] or report.get('singular_or_numerically_rank_deficient_nodes')):
        raise ValueError('导出网格存在精确零面积三角形或奇异变换；请查看质量报告，不能直接删面视作修复。')
    return report
