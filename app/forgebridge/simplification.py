"""Adaptive, per-material index-only simplification after CAD tessellation.

The requested value is a *retained triangle fraction*, not a CAD tolerance.
Material joins and disconnected parts stay intact. Local attribute seams
can change as the requested triangle budget gets smaller. Failed candidates fall back to their original component.
No sampled or topological check here is a global CAD-distance certificate.
"""
import copy
import json
import math
import os
import struct
import tempfile
from pathlib import Path

import numpy as np

from .glb import Scene
from . import local_detail
from .surface_settings import DEFAULT_SURFACE

MIN_COMPONENT_TRIANGLES = 5


def validate_ratio(value):
    value = float(value)
    if not math.isfinite(value) or not .01 <= value <= 1.:
        raise ValueError('面数保留比例必须在 0.01 到 1.00 之间。')
    return value


def _roots(parent):
    while True:
        q = parent[parent]
        if np.array_equal(q, parent):
            return parent
        parent = q


def _components(tri, n):
    """Vectorised union/find, with no SciPy dependency in the offline app."""
    parent = np.arange(n, dtype=np.int64)
    a = tri[:, [0, 1]].ravel()
    b = tri[:, [1, 2]].ravel()
    while True:
        before = parent.copy()
        u, v = parent[a], parent[b]
        np.minimum.at(parent, np.maximum(u, v), np.minimum(u, v))
        parent = _roots(parent)
        if np.array_equal(parent, before):
            break
    labels = parent[tri[:, 0]]
    order = np.argsort(labels, kind='stable')
    cuts = np.flatnonzero(np.diff(labels[order])) + 1
    return np.split(order, cuts)


def _largest_primitive_island(scene, primitive, stretch):
    positions = scene.accessor(primitive['attributes']['POSITION'])
    indices = (scene.accessor(primitive['indices']).ravel()
               if 'indices' in primitive else np.arange(len(positions)))
    if not len(indices):
        return 0.
    physical, mapping = np.unique(positions, axis=0, return_inverse=True)
    faces = mapping[indices].reshape(-1, 3)
    world = physical @ stretch.T
    groups = _components(faces, len(physical))
    return max(np.linalg.norm(np.ptp(world[np.unique(faces[g])], axis=0)) for g in groups)


def _topology(pos, tri):
    edges = np.sort(np.concatenate((tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]])), axis=1)
    unique, count = np.unique(edges, axis=0, return_counts=True)
    used = np.unique(tri)
    return {'euler': int(len(used)-len(unique)+len(tri)),
            'boundary_edges': int(np.sum(count == 1)),
            'nonmanifold_edges': int(np.sum(count > 2)),
            'components': len(_components(tri, len(pos))),
            'boundary': unique[count == 1]}


def _volume(pos, tri):
    p = pos-pos.mean(axis=0)
    return float(np.einsum('ij,ij->i', p[tri[:, 0]], np.cross(p[tri[:, 1]], p[tri[:, 2]])).sum()/6)


def _surface_area(pos, faces):
    cross = np.cross(pos[faces[:, 1]] - pos[faces[:, 0]],
                     pos[faces[:, 2]] - pos[faces[:, 0]])
    return np.linalg.norm(cross, axis=1) * .5


def _edge_ids(edges, vertex_count):
    ordered = np.sort(edges, axis=1).astype(np.int64, copy=False)
    return ordered[:, 0] * vertex_count + ordered[:, 1]


def _shared_positions(scene, primitives):
    """Only positions used by multiple primitives of the same mesh need stitching."""
    if len(primitives) < 2:
        return None
    groups = [np.unique(_position_keys(scene.accessor(p['attributes']['POSITION'])))
              for p in primitives]
    xyz, counts = np.unique(np.concatenate(groups), return_counts=True)
    return xyz[counts > 1]


def _position_keys(positions):
    dtype = np.dtype([(axis, '<f4') for axis in ('x', 'y', 'z')])
    return np.ascontiguousarray(positions, dtype='<f4').view(dtype).ravel()


def _component(pos, original_tri, normals, welded_pos, welded_tri, orig_to_weld, rows,
               ratio, native, metrics, vertex_locks, reference_span):
    old_ids, inverse = np.unique(original_tri[rows], return_inverse=True)
    p = np.ascontiguousarray(pos[old_ids], dtype='<f4')
    t = inverse.reshape(-1, 3).astype(np.uint32)
    n = None if normals is None else normals[old_ids].astype('<f4')
    fallback = (p, t, n)
    if len(t) < MIN_COMPONENT_TRIANGLES:
        return fallback, 'small_component'
    ids, inverse = np.unique(welded_tri[rows], return_inverse=True)
    physical = welded_pos[ids].astype(np.float64)
    faces = inverse.reshape(-1, 3)
    before = _topology(physical, faces)
    if before['nonmanifold_edges']:
        return fallback, 'source_nonmanifold'
    local_ids = np.searchsorted(ids, orig_to_weld[old_ids])
    locked = np.zeros(len(p), bool) if vertex_locks is None else vertex_locks[old_ids]
    locked_ids = np.unique(local_ids[locked])
    material_border = before['boundary']
    if len(locked_ids):
        material_border = material_border[np.isin(material_border, locked_ids).all(axis=1)]
    else:
        material_border = material_border[:0]
    protected_edges = _edge_ids(material_border, len(physical))
    old_bounds = np.stack((physical.min(axis=0), physical.max(axis=0)))
    extent = old_bounds[1] - old_bounds[0]
    diagonal = float(np.linalg.norm(extent))
    area0 = _surface_area(physical, faces).sum()
    closed = before['boundary_edges'] == 0
    volume0 = _volume(physical, faces) if closed else 0.
    target = min(len(t), max(4 if closed else 1, math.ceil(len(t)*ratio)))
    relaxation = (1. - ratio) ** 1.5
    # Start with normal-aware collapses. A harder target earns a larger
    # geometric budget and permits rewiring internal attribute seams.
    passes = [('detail', .001, .5, False),
              ('balanced', .002 + .011*relaxation, .28, True),
              ('visual', .004 + .047*relaxation, .12, True)]
    best = fallback
    best_locks = locked
    best_physical_ids = local_ids
    reason = 'error_boundary_or_topology_protected'
    metrics['attempts'] = []
    def budgets():
        for options in passes:
            yield target, options
        # If a low-count candidate damaged the shell, recover detail locally
        # instead of reverting directly to an earlier, much denser result.
        if not any('rejected' in attempt for attempt in metrics['attempts']):
            return
        low = target
        for _ in range(8):
            high = len(best[1])
            if high-low <= max(1, high//1000):
                break
            middle = (high+low)//2
            yield middle, passes[-1]
            if len(best[1]) == high:
                low = middle

    for requested, (name, limit, weight, permissive) in budgets():
        candidate, error = native.simplify_indices(p, t, n, requested, max_error=limit,
            lock_border=not permissive, permissive=permissive, normal_weight=weight,
            vertex_locks=locked if len(locked_ids) else None)
        attempt = {'pass': name, 'triangle_budget': requested, 'triangles': len(candidate), 'error_limit': limit}
        metrics['attempts'].append(attempt)
        if not math.isfinite(error) or error < 0 or error > limit + 1e-7:
            reason = attempt['rejected'] = 'native_error_budget'
            continue
        if len(candidate) >= len(best[1]):
            continue
        if candidate.ndim != 2 or candidate.shape[1] != 3 or not len(candidate) or candidate.min()<0 or candidate.max()>=len(p):
            reason = attempt['rejected'] = 'invalid_indices'
            continue
        mapped = local_ids[candidate]
        areas = _surface_area(physical, mapped)
        if np.any(areas <= 0):
            reason = attempt['rejected'] = 'float32_degenerate_candidate'
            continue
        after = _topology(physical, mapped)
        used = np.unique(candidate)
        out = p[used]
        out_bounds = np.stack((out.min(axis=0), out.max(axis=0)))
        delta = np.abs(old_bounds - out_bounds)
        area_change = abs(areas.sum() / max(area0, 1e-30) - 1.)
        bounds_limit = np.maximum(extent * (.006 + .035*relaxation), diagonal*.0015)
        # Keep each source island, avoid cracks in closed solids and preserve
        # physical edges shared between materials. A local hole may simplify.
        if after['components'] != 1 or after['nonmanifold_edges'] or (closed != (after['boundary_edges'] == 0)):
            reason = attempt['rejected'] = 'connectivity_guard'
            continue
        if abs(after['euler'] - before['euler']) > (2 if permissive and ratio <= .25 else 0):
            reason = attempt['rejected'] = 'topology_change_limit'
            continue
        if len(locked_ids) and (not np.isin(locked_ids, local_ids[used]).all()
                or not np.isin(protected_edges, _edge_ids(after['boundary'], len(physical))).all()):
            reason = attempt['rejected'] = 'material_seam'
            continue
        if np.any(delta > np.maximum(bounds_limit, 1e-8)) or area_change > .025 + .10*relaxation:
            reason = attempt['rejected'] = 'envelope_or_area_guard'
            continue
        if closed and abs(volume0) > max(diagonal**3*1e-10, 1e-24):
            volume_ratio = _volume(physical, mapped) / volume0
            if abs(1. - volume_ratio) > .03 + .13*relaxation:
                reason = attempt['rejected'] = 'closed_volume_guard'
                continue
        best = (out, np.searchsorted(used, candidate), None if n is None else n[used])
        best_locks = locked[used]
        best_physical_ids = local_ids[used]
        metrics.update(selected_pass=name, relative_error=float(error), relative_error_limit=limit,
                       euler_change=after['euler']-before['euler'],
                       relative_area_change=float(area_change),
                       max_axis_bounds_change_m=float(delta.max()))
        if len(candidate) <= target + 1:
            break
    refined, detail = local_detail.refine(*best, best_locks, ratio, reference_span, native)
    if len(refined) < len(best[1]):
        mapped = best_physical_ids[refined]
        q, coarse, normals_out = best
        # Validate the assembled shell as well as the individual patches. A new
        # interior edge of a patch could coincide with an edge on its host.
        valid = local_detail.same_surface_boundary(best_physical_ids[coarse], mapped, len(physical))
        used, inverse = np.unique(refined, return_inverse=True)
        out = q[used]
        delta = np.abs(old_bounds - np.stack((out.min(axis=0), out.max(axis=0))))
        area_change = abs(_surface_area(physical, mapped).sum() / max(area0, 1e-30) - 1.)
        bounds_limit = np.maximum(extent * (.006 + .035*relaxation), max(diagonal*.0015, 1e-8))
        valid = valid and np.all(delta <= bounds_limit) and area_change <= .025 + .10*relaxation
        if closed and abs(volume0) > max(diagonal**3*1e-10, 1e-24):
            valid = valid and abs(_volume(physical, mapped)/volume0 - 1.) <= .03 + .13*relaxation
        if valid:
            best = (out, inverse.reshape(-1, 3), None if normals_out is None else normals_out[used])
            metrics.update(local_detail=detail, relative_area_change=float(area_change),
                           max_axis_bounds_change_m=float(delta.max()))
    return best, None if best is not fallback else reason


def simplify_primitive(pos, tri, normals, ratio, native=None, vertex_locks=None, reference_span=0.):
    ratio = validate_ratio(ratio)
    pos = np.asarray(pos); tri = np.asarray(tri, dtype=np.int64)
    record = {'source_triangles': len(tri), 'output_triangles': len(tri), 'protected_components': [], 'components': 0, 'component_metrics': []}
    if ratio == 1. or len(tri) == 0:
        return pos, tri, normals, record
    if native is None:
        from . import meshopt_backend as native
    # Group by physical connected component, but do not weld the arrays fed
    # into the attribute-aware index-only simplifier.
    welded_pos, orig_to_weld = np.unique(pos, axis=0, return_inverse=True)
    welded_tri = orig_to_weld[tri]
    groups = _components(welded_tri, len(welded_pos))
    record['components'] = len(groups)
    if len(groups)>1:
        # Separation between islands is not a part dimension.
        largest = max(np.linalg.norm(np.ptp(welded_pos[np.unique(welded_tri[g])], axis=0)) for g in groups)
        reference_span = max(reference_span, largest)
    positions, triangles, normal_arrays = [], [], []
    offset = 0
    for number, rows in enumerate(groups):
        metric = {'component': number, 'source_triangles': len(rows)}
        result, protected = _component(pos, tri, normals, welded_pos, welded_tri, orig_to_weld, rows, ratio, native, metric, vertex_locks, reference_span)
        p, t, n = result
        metric.update(output_triangles=len(t), protected_reason=protected)
        record['component_metrics'].append(metric)
        positions.append(p); triangles.append(t+offset)
        if normals is not None: normal_arrays.append(n)
        offset += len(p)
        if protected:
            record['protected_components'].append({'component': number, 'triangles': len(rows), 'reason': protected})
    out_pos = np.concatenate(positions)
    out_tri = np.concatenate(triangles)
    out_norm = np.concatenate(normal_arrays) if normals is not None else None
    record['output_triangles'] = len(out_tri)
    return out_pos, out_tri, out_norm, record


def simplify_glb(path, ratio=1., emit=None, *, node_ratios=None, cached_primitive=None, cad_surfaces=None, node_policies=None, default_policy=DEFAULT_SURFACE, reference_span=0., cad_wiring=None):
    """Rewrite mesh accessors; a node-specific request forks only distinct instances.

    ``cad_wiring`` names the nodes whose polygon mode must define edge flow even
    when nothing is being reduced (``True`` means every node that has a CAD
    surface record). MoI has no retention control, so a wiring mode at 100% still
    has to sample the analytic surfaces; the surface angle then sets density.
    """
    from .mesh_variants import mesh_counts, split_instances
    ratio = validate_ratio(ratio)
    scene = Scene(path)
    active_nodes = {i for i, _, _ in scene.walk() if 'mesh' in scene.nodes[i]}
    active = {scene.nodes[i]['mesh'] for i in active_nodes}
    settings = {i: validate_ratio(r) for i, r in (node_ratios or {}).items()}
    if not settings.keys() <= active_nodes:
        scene.close()
        raise ValueError('减面设置含有无网格或不存在的节点。')
    defaults = 1. if node_ratios is not None else ratio
    needs_reduction = any(settings.get(i, defaults) < 1. for i in active_nodes)
    wired_nodes = (active_nodes if cad_wiring is True else
                   {int(i) for i in (cad_wiring or ())} & active_nodes)
    references = (local_detail.instance_references(scene, active, _largest_primitive_island)
                  if needs_reduction else {})
    default_choice = (defaults, default_policy)
    choices = {i:(r, (node_policies or {}).get(i,DEFAULT_SURFACE) if str(scene.nodes[i]['mesh']) in (cad_surfaces or {}) else DEFAULT_SURFACE) for i,r in settings.items()}
    variants = split_instances(scene, choices, default_choice) if choices else {}
    active = {scene.nodes[i]['mesh'] for i in active_nodes}
    # Forked slots keep their source mesh id, so match the CAD record through the variant map.
    wiring = {scene.nodes[i]['mesh'] for i in wired_nodes if 'mesh' in scene.nodes[i]
              and str(variants.get(scene.nodes[i]['mesh'], (scene.nodes[i]['mesh'], None))[0]) in (cad_surfaces or {})}
    counts = mesh_counts(scene)
    count = sum(counts[m][0] for m in active)
    vertices = sum(counts[m][1] for m in active)
    def mesh_ratio(mi):
        return variants.get(mi, (mi, default_choice))[1][0]
    if node_ratios is not None:
        ratio = sum(counts[m][0]*mesh_ratio(m) for m in active)/count if count else 1.
    report = {'schema': 'forgebridge.retention.v3', 'requested_ratio': ratio,
              'source_triangles': int(count), 'output_triangles': int(count), 'actual_ratio': 1.,
              'source_vertices': int(vertices), 'output_vertices': int(vertices), 'actual_vertex_ratio': 1.,
              'counts_scope': 'sum per primitive in unique meshes; attribute splits included',
              'method': ('cad_iso_cells_at_surface_angle' if wiring and not needs_reduction
                         else 'unchanged' if ratio == 1. else 'adaptive_index_only_with_local_detail'),
              'local_detail': local_detail.empty_counts(),
              'relative_error_limit': 0. if ratio == 1. else .004 + .047*(1-ratio)**1.5,
              'relative_error_metric': 'Primary stage only: normalized meshoptimizer position/attribute error per component.',
              'local_relative_error_limit': 0. if ratio == 1. else .018 + .14*(1-ratio)**1.25,
              'local_relative_error_metric': 'Additional stage: normalized to each selected patch or small part. Neither metric measures distance to the CAD surface.',
              'protected_primitives': 0, 'primitives': [],
              'limits': 'Local edge flow and small holes may change. Component and material identity retained. No global CAD-distance or self-intersection guarantee.'}
    if node_ratios is not None:
        report['counts_scope'] = 'unique active output mesh variants compared with their own source geometry'
        report['per_node'] = True
        most_reduced = min((mesh_ratio(m) for m in active), default=1.)
        if most_reduced < 1.:
            report['relative_error_limit'] = .004 + .047*(1-most_reduced)**1.5
            report['local_relative_error_limit'] = .018 + .14*(1-most_reduced)**1.25
    if not needs_reduction and not wiring:
        report['target_reached'] = True
        scene.close()
        return report
    from . import meshopt_backend as native
    data = copy.deepcopy(scene.data)
    data['accessors'] = []; data['bufferViews'] = []; data['buffers'] = [{'byteLength': 0}]
    cache = {}
    temp = Path(str(path)+'.retention.tmp')
    try:
        with tempfile.TemporaryFile() as binary:
            def add_array(array, metadata, target=None):
                array = np.ascontiguousarray(array)
                offset = binary.tell(); binary.write(array.tobytes())
                binary.write(b'\0'*(-binary.tell() % 4))
                view = {'buffer': 0, 'byteOffset': offset, 'byteLength': array.nbytes}
                if target: view['target'] = target
                view_id = len(data['bufferViews']); data['bufferViews'].append(view)
                a = {k: copy.deepcopy(v) for k, v in metadata.items() if k not in ('bufferView', 'byteOffset', 'sparse')}
                a['bufferView'] = view_id; a['count'] = len(array)
                identifier = len(data['accessors']); data['accessors'].append(a)
                return identifier

            def copy_accessor(identifier, target=None):
                if identifier not in cache:
                    cache[identifier] = add_array(scene.accessor(identifier), scene.data['accessors'][identifier], target)
                return cache[identifier]

            for mi, mesh in enumerate(data.get('meshes', [])):
                original, choice = variants.get(mi, (mi, default_choice))
                rate, policy = choice
                reduce_mesh = mi in active and (rate < 1. or mi in wiring)
                # Shared boundary positions only unlock the triangle reducer.
                shared = _shared_positions(scene, mesh['primitives']) if reduce_mesh and rate < 1. else None
                for pi, primitive in enumerate(mesh['primitives']):
                    attrs = primitive['attributes']
                    supported = (reduce_mesh and primitive.get('mode', 4) == 4
                                 and set(attrs) <= {'POSITION', 'NORMAL'} and not primitive.get('targets')
                                 and not primitive.get('extensions') and not data.get('skins') and not data.get('animations'))
                    if supported:
                        pos = scene.accessor(attrs['POSITION']).copy()
                        tri = (scene.accessor(primitive['indices']).ravel().astype(np.int64) if 'indices' in primitive else np.arange(len(pos))).reshape(-1, 3)
                        normals = scene.accessor(attrs['NORMAL']).copy() if 'NORMAL' in attrs else None
                        if emit: emit('progress', percent=85, message=f'网格减面 · 几何 {mi+1} / {len(data["meshes"])}')
                        locked = np.isin(_position_keys(pos), shared) if shared is not None and len(shared) else None
                        def compute():
                            model = (cad_surfaces or {}).get(str(original))
                            reason = None
                            if model and len(mesh['primitives'])==1:
                                from .cad_cells import CAD_CANDIDATE_ERRORS, tessellate
                                try:
                                    return tessellate(model,pos,tri,rate,policy)
                                except CAD_CANDIDATE_ERRORS as exc:
                                    reason = str(exc).strip() or type(exc).__name__
                            result = simplify_primitive(pos,tri,normals,rate,native,locked,max(reference_span,references.get(original,0.)))
                            if reason: result[3]['cad_fallback_reason'] = reason
                            return result
                        p, t, n, record = (cached_primitive(original, pi, choice, compute)
                                           if cached_primitive is not None else compute())
                        if 'cad_runs' in record:
                            extra=primitive.setdefault('extras',{})
                            extra['forgebridgeCadRuns']=record.pop('cad_runs')
                            extra['forgebridgeCadSeams']=record.pop('cad_seams')
                            extra['forgebridgeCadParameters']=record['cad_parameters']
                            report['method']='cad_iso_cells_with_triangle_fallback'
                        elif 'cad_fallback_reason' in record:
                            primitive.setdefault('extras',{})['forgebridgeCadFallback']=record['cad_fallback_reason']
                        for component in record['component_metrics']:
                            for key, value in component.get('local_detail', {}).items():
                                report['local_detail'][key] += value
                        record.update(mesh=mi, primitive=pi, requested_ratio=rate)
                        report['primitives'].append(record)
                        report['protected_primitives'] += bool(record['protected_components'] or len(t) > math.ceil(len(tri)*rate)+2)
                        report['output_triangles'] += len(t)-len(tri)
                        if len(p) != len(pos):
                            # The CAD cell grid may also carry more triangles than the
                            # source mesh (splitting an opening outline adds vertices),
                            # so the position accessor has to follow the new indices.
                            report['output_vertices'] += len(p) - len(pos)
                            primitive['attributes'] = {'POSITION': add_array(p.astype('<f4'), {'componentType': 5126, 'type': 'VEC3', 'min': p.min(0).tolist(), 'max': p.max(0).tolist()}, 34962)}
                            if n is not None: primitive['attributes']['NORMAL'] = add_array(n.astype('<f4'), {'componentType': 5126, 'type': 'VEC3'}, 34962)
                            primitive['indices'] = add_array(t.astype('<u2' if len(p) <= 65535 else '<u4').reshape(-1, 1), {'componentType': 5123 if len(p) <= 65535 else 5125, 'type': 'SCALAR'}, 34963)
                            continue
                    elif reduce_mesh:
                        report['protected_primitives'] += 1
                        report['primitives'].append({'mesh': mi, 'primitive': pi, 'reason': 'unsupported_attributes_or_deformation_preserved'})
                    primitive['attributes'] = {key: copy_accessor(value, 34962) for key, value in attrs.items()}
                    if 'indices' in primitive: primitive['indices'] = copy_accessor(primitive['indices'], 34963)
                    for target in primitive.get('targets', []):
                        for key, value in target.items(): target[key] = copy_accessor(value, 34962)
            for skin in data.get('skins', []):
                if 'inverseBindMatrices' in skin: skin['inverseBindMatrices'] = copy_accessor(skin['inverseBindMatrices'])
            for animation in data.get('animations', []):
                for sampler in animation.get('samplers', []):
                    for key in ('input', 'output'): sampler[key] = copy_accessor(sampler[key])
            for image in data.get('images', []):
                if 'bufferView' in image:
                    old = scene.data['bufferViews'][image['bufferView']]
                    start = scene.binary_offset+old.get('byteOffset', 0)
                    raw = scene._buffer[start:start+old['byteLength']]
                    offset = binary.tell(); binary.write(raw); binary.write(b'\0'*(-binary.tell() % 4))
                    image['bufferView'] = len(data['bufferViews'])
                    data['bufferViews'].append({'buffer': 0, 'byteOffset': offset, 'byteLength': len(raw)})
            size = binary.tell(); data['buffers'][0]['byteLength'] = size
            raw = json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
            raw += b' '*(-len(raw) % 4)
            total = 28+len(raw)+size
            if total >= 2**32: raise ValueError('GLB 文件超过 4 GiB 格式上限，请拆分装配。')
            with temp.open('wb') as output:
                output.write(struct.pack('<4sII', b'glTF', 2, total)); output.write(struct.pack('<I4s', len(raw), b'JSON')); output.write(raw)
                output.write(struct.pack('<I4s', size, b'BIN\0')); binary.seek(0)
                while chunk := binary.read(4*1024*1024): output.write(chunk)
        scene.close()
        os.replace(temp, path)
    finally:
        scene.close()
        if temp.exists(): temp.unlink()
    report['actual_ratio'] = report['output_triangles']/report['source_triangles'] if report['source_triangles'] else 1.
    report['actual_vertex_ratio'] = report['output_vertices'] / vertices if vertices else 1.
    report['max_relative_error'] = max((m['relative_error'] for p in report['primitives'] for m in p.get('component_metrics', []) if m.get('relative_error') is not None and m.get('protected_reason') is None), default=0.)
    report['target_reached'] = report['output_triangles'] <= math.ceil(report['source_triangles']*ratio)+2
    return report
