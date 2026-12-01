"""Full-resolution GLB geometry for display, independent of Qt/OpenGL.

No sampling, clustering, welding or replacement geometry is permitted here.
Instances share buffers by accessor identity, including meshes repeated by OCCT.
Optional polygon display derives the FBX export topology from the source GLB;
it is not a readback of an FBX file or an independent CAD accuracy check.
"""
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
import numpy as np
from .glb import Scene


@dataclass
class Geometry:
    positions: np.ndarray
    normals: np.ndarray
    triangles: np.ndarray
    generated_normals: bool = False
    # Polygon boundaries only. None preserves the original triangle edge path.
    edges: np.ndarray = None
    topology: dict = None
    pick_bounds: np.ndarray = None
    # Set when the requested polygon layout was refused by the limits and this
    # geometry is being shown as its source triangles instead.
    polygon_fallback: str = None

    @property
    def edge_index_count(self):
        return self.triangles.size * 2 if self.edges is None else self.edges.size


@dataclass
class Instance:
    node: int
    geometry: int
    matrix: np.ndarray
    color: tuple
    double_sided: bool
    mirrored: bool


@dataclass
class PreviewGeometry:
    geometries: list
    instances: list
    nodes: list
    summary: dict
    warnings: list
    instance_bounds: np.ndarray

    @property
    def center(self):
        return np.mean(self.summary['bounds_m'], axis=0)

    @property
    def radius(self):
        bounds = np.asarray(self.summary['bounds_m'])
        return max(float(np.linalg.norm(bounds[1] - bounds[0]) / 2), 1e-9)


def _polygon_geometry(positions, normals, triangles, polygon_mode, cad_runs=None):
    from .topology import build_topology, polygon_buffers, boundary_edges

    # Make exactly the same topology decision as export: raw authored normals,
    # or None. Preview-only flat expansion/normalization must happen afterward.
    result = build_topology(positions, normals, triangles, polygon_mode, cad_runs=cad_runs)
    corners, offsets, local_triangles = polygon_buffers(result.polygons, result.positions, result.corner_rasters)
    sizes = np.diff(offsets)
    raster = corners[local_triangles]
    edges = boundary_edges(corners, offsets)
    display_positions = np.asarray(result.positions, dtype=np.float64)
    generated = result.normals is None
    if generated:
        # Retain a separate corner for each polygon so absent source normals do
        # not smooth a hard edge. A quad's two raster triangles share its normal.
        expanded = display_positions[corners]
        shaded = expanded[local_triangles]
        cross = np.cross(shaded[:, 1]-shaded[:, 0], shaded[:, 2]-shaded[:, 0])
        vectors = (np.add.reduceat(cross, np.r_[0, np.cumsum(sizes-2)[:-1]], axis=0)
                   if len(sizes) else np.empty((0, 3)))
        lengths = np.linalg.norm(vectors, axis=1, keepdims=True)
        if np.any(lengths <= 1e-30):
            raise ValueError('完整预览失败：无 NORMAL 的多边形包含退化面。')
        display_normals = np.repeat(vectors / lengths, sizes, axis=0)
        raster = local_triangles
        edges = boundary_edges(np.arange(len(corners)), offsets)
        display_positions = expanded
    else:
        display_normals = np.asarray(result.normals, dtype=np.float64)
        lengths = np.linalg.norm(display_normals, axis=1, keepdims=True)
        if not np.isfinite(display_normals).all() or np.any(lengths <= 1e-30):
            raise ValueError('完整预览失败：派生多边形包含无效顶点法线。')
        display_normals = display_normals / lengths
    rendered_positions = np.ascontiguousarray(display_positions, dtype=np.float32)
    # Existing GL buffers store float32. A representable source triangle can
    # have midpoint/centroid samples too close to its large local origin for
    # that format. Fail explicitly instead of displaying collapsed/inside-out
    # faces and presenting the image as complete export topology.
    for start in range(0, len(raster), 250000):
        rows = raster[start:start + 250000]
        reference = display_positions[rows]
        actual = rendered_positions[rows].astype(np.float64)
        ref_cross = np.cross(reference[:, 1] - reference[:, 0], reference[:, 2] - reference[:, 0])
        actual_cross = np.cross(actual[:, 1] - actual[:, 0], actual[:, 2] - actual[:, 0])
        invalid = np.einsum('ij,ij->i', ref_cross, actual_cross) <= 0
        if invalid.any():
            first = start + int(np.flatnonzero(invalid)[0])
            raise ValueError(f'导出拓扑预览失败：float32 显示坐标使光栅三角形 {first} 退化或反转；'
                             '未省略面，GLB 和 FBX 导出数据未改动。')
    quantization = np.abs(rendered_positions.astype(np.float64) - display_positions)
    counts = {'triangles': int(np.count_nonzero(sizes == 3)),
              'quads': int(np.count_nonzero(sizes == 4)),
              'polygons': len(sizes), 'polygon_vertices': int(sizes.sum()),
              'wire_segments': len(edges)}
    if polygon_mode == 'ngons':
        counts['ngons'] = int(np.count_nonzero(sizes > 4))
    widths, frequencies = np.unique(sizes, return_counts=True)
    histogram = {str(int(width)):int(n) for width,n in zip(widths,frequencies)}
    topology = {'source_triangles': len(triangles), 'polygon_counts': counts, 'side_histogram':histogram,
                'metrics': result.metrics,
                'render_float32_invalid_raster_triangles': 0,
                'render_float32_max_coordinate_error_m': float(quantization.max(initial=0))}
    return Geometry(rendered_positions, np.ascontiguousarray(display_normals, dtype=np.float32),
                    np.ascontiguousarray(raster, dtype=np.uint32), generated,
                    np.ascontiguousarray(edges, dtype=np.uint32), topology)


def _geometry(scene, primitive, polygon_mode='triangles'):
    attributes = primitive['attributes']
    positions = scene.accessor(attributes['POSITION']).astype(np.float32, copy=True)
    if positions.ndim != 2 or positions.shape[1] != 3 or not np.isfinite(positions).all():
        raise ValueError('完整预览失败：顶点坐标无效。')
    indices = (scene.accessor(primitive['indices']).ravel().astype(np.int64, copy=True)
               if 'indices' in primitive else np.arange(len(positions), dtype=np.int64))
    if len(indices) % 3 or (len(indices) and (indices.min() < 0 or indices.max() >= len(positions))):
        raise ValueError('完整预览失败：三角形索引无效。')
    triangles = indices.reshape(-1, 3).astype(np.uint32)
    generated = 'NORMAL' not in attributes
    if polygon_mode != 'triangles':
        normals = None if generated else scene.accessor(attributes['NORMAL']).astype(np.float32, copy=True)
        if normals is not None and (normals.shape != positions.shape or not np.isfinite(normals).all()):
            raise ValueError('完整预览失败：顶点法线无效。')
        extras = primitive.get('extras', {})
        from .topology import TopologyError
        try:
            return _polygon_geometry(positions, normals, triangles, polygon_mode,
                                     extras.get('forgebridgeCadRuns'))
        except TopologyError as exc:
            # A refused layout must not cost the user the view of the model.
            # Nothing is substituted: the same triangles are drawn, and the
            # caller says so in the warning list.
            geometry = _geometry(scene, primitive, 'triangles')
            geometry.polygon_fallback = str(exc)
            return geometry
    if generated:
        # glTF specifies flat normals when NORMAL is absent. Expand vertices,
        # retaining every original triangle and its winding exactly.
        points = positions[triangles]
        vectors = np.cross(points[:, 1] - points[:, 0], points[:, 2] - points[:, 0])
        lengths = np.linalg.norm(vectors, axis=1, keepdims=True)
        if np.any(lengths <= 1e-30):
            raise ValueError('完整预览失败：无 NORMAL 的网格包含退化三角形。')
        normals = np.repeat(vectors / lengths, 3, axis=0).astype(np.float32)
        positions = points.reshape(-1, 3)
        triangles = np.arange(len(positions), dtype=np.uint32).reshape(-1, 3)
    else:
        normals = scene.accessor(attributes['NORMAL']).astype(np.float32, copy=True)
        if normals.shape != positions.shape or not np.isfinite(normals).all():
            raise ValueError('完整预览失败：顶点法线无效。')
        lengths = np.linalg.norm(normals, axis=1, keepdims=True)
        if np.any(lengths <= 1e-30):
            raise ValueError('完整预览失败：存在零长度顶点法线。')
        normals /= lengths
    return Geometry(np.ascontiguousarray(positions), np.ascontiguousarray(normals),
                    np.ascontiguousarray(triangles), generated)


def load_geometry(path, *, polygon_mode='triangles', node_modes=None):
    from .topology import MODES
    node_modes = node_modes or {}
    if polygon_mode not in MODES or any(mode not in MODES for mode in node_modes.values()):
        raise ValueError('未知多边形预览模式：' + str(polygon_mode))
    path = Path(path)
    if path.suffix.lower() == '.npz':
        raise ValueError('旧版 NPZ 是减面预览，不能用于完整几何检查。请重新转换或打开完整 GLB。')
    if path.suffix.lower() != '.glb':
        raise ValueError('完整预览只接受 GLB 文件。')
    scene = Scene(path)
    try:
        geometries, instances, cache, warnings, tree = [], [], {}, set(), []
        instance_bounds = []
        bounds_min = np.full(3, np.inf)
        bounds_max = np.full(3, -np.inf)
        vertices = triangles = 0
        materials = scene.data.get('materials', [])
        for node, parent, matrix in scene.walk():
            if not np.isfinite(matrix).all() or not np.allclose(matrix[3], [0, 0, 0, 1]):
                raise ValueError('完整预览失败：装配变换无效。')
            determinant = float(np.linalg.det(matrix[:3, :3]))
            if not np.isfinite(determinant) or determinant == 0:
                raise ValueError('完整预览失败：装配变换不可逆。')
            tree.append({'id': node, 'parent': parent,
                         'name': scene.nodes[node].get('name', f'部件 {node + 1}')})
            if 'mesh' not in scene.nodes[node]:
                continue
            for primitive in scene.data['meshes'][scene.nodes[node]['mesh']]['primitives']:
                if primitive.get('mode', 4) != 4:
                    raise ValueError('完整预览仅支持三角网格；该 GLB 含点或线，未静默省略。')
                a = primitive['attributes']
                layout = node_modes.get(node, polygon_mode)
                key = (a['POSITION'], a.get('NORMAL'), primitive.get('indices'), layout)
                if key not in cache:
                    cache[key] = len(geometries)
                    geometries.append(_geometry(scene, primitive, layout))
                geometry_index = cache[key]
                geometry = geometries[geometry_index]
                material = materials[primitive['material']] if 'material' in primitive else {}
                pbr = material.get('pbrMetallicRoughness', {})
                color = tuple(pbr.get('baseColorFactor', [1, 1, 1, 1]))
                if len(color) != 4 or not np.isfinite(color).all():
                    raise ValueError('完整预览失败：材质颜色无效。')
                if material.get('alphaMode', 'OPAQUE') != 'OPAQUE' or color[3] != 1:
                    warnings.add('透明材质以不透明方式检查几何')
                if any(k.endswith('Texture') for k in pbr) or 'normalTexture' in material:
                    warnings.add('预览未显示贴图')
                if geometry.generated_normals:
                    warnings.add('缺少 NORMAL 的网格按原三角形生成平面法线' if polygon_mode == 'triangles'
                                 else '缺少 NORMAL 的网格按导出多边形生成平面法线')
                instances.append(Instance(node, geometry_index, matrix.copy(), color,
                                          bool(material.get('doubleSided', False)), determinant < 0))
                vertices += len(geometry.positions)
                triangles += len(geometry.triangles)
                # Bound the transformed original vertices, never a replacement box.
                low, high = np.full(3, np.inf), np.full(3, -np.inf)
                for start in range(0, len(geometry.positions), 250000):
                    points = geometry.positions[start:start + 250000].astype(np.float64)
                    points = points @ matrix[:3, :3].T + matrix[:3, 3]
                    if len(points):
                        low = np.minimum(low, points.min(axis=0))
                        high = np.maximum(high, points.max(axis=0))
                instance_bounds.append((low, high))
                bounds_min = np.minimum(bounds_min, low)
                bounds_max = np.maximum(bounds_max, high)
        histogram = Counter()
        for instance in instances:
            geometry = geometries[instance.geometry]
            histogram.update(geometry.topology['side_histogram'] if geometry.topology else {'3':len(geometry.triangles)})
        fallback = [g for g in geometries if g.polygon_fallback]
        if fallback:
            warnings.add(f'{len(fallback)} 个几何体的多边形布线被上限拒绝，视图按三角面显示（几何未改动）：'
                         + fallback[0].polygon_fallback
                         + '；要真的得到多边面，请调粗网格偏差，或设 FORGEBRIDGE_MAX_FACES / '
                           'FORGEBRIDGE_MAX_WORKING_MB 放宽上限')
        if not triangles:
            raise ValueError('完整预览失败：没有三角网格。')
        summary = {'vertices': vertices, 'triangles': triangles, 'side_histogram':dict(histogram),
                   'mesh_primitives': len(instances), 'nodes': len(tree), 'tree': tree,
                   'bounds_m': [bounds_min.tolist(), bounds_max.tolist()],
                   'size_mm': ((bounds_max - bounds_min) * 1000).tolist(),
                   'preview_mode': 'full_mesh', 'omitted_primitives': 0,
                   'unique_geometry_buffers': len(geometries),
                   'unique_triangles': sum(len(g.triangles) for g in geometries)}
        if polygon_mode != 'triangles' or node_modes:
            keys = ('triangles', 'quads', 'polygons', 'polygon_vertices', 'wire_segments')
            if polygon_mode == 'ngons' or node_modes:
                keys += ('ngons',)
            def counts(g):
                if g.topology:
                    return g.topology['polygon_counts']
                n = len(g.triangles)
                return dict(triangles=n, quads=0, ngons=0, polygons=n, polygon_vertices=n*3, wire_segments=n*3)
            unique_counts = {key: sum(counts(g).get(key, 0) for g in geometries) for key in keys}
            instance_counts = {key: sum(counts(geometries[i.geometry]).get(key, 0) for i in instances) for key in keys}
            def source_count(g):
                return g.topology['source_triangles'] if g.topology else len(g.triangles)
            quantization = max((g.topology['render_float32_max_coordinate_error_m'] for g in geometries if g.topology), default=0.)
            summary.update(preview_mode='derived_fbx_polygon_topology', polygon_mode='per_node' if node_modes else polygon_mode,
                           topology_source='GLB-derived FBX export topology; not FBX consumer readback',
                           fbx_consumer_readback=False,
                           unique_polygon_counts=unique_counts, instance_polygon_counts=instance_counts,
                           unique_source_triangles=sum(source_count(g) for g in geometries),
                           source_triangles=sum(source_count(geometries[i.geometry]) for i in instances),
                           unique_geometry_scope='shared accessor buffers, not FBX mesh objects',
                           render_float32_invalid_raster_triangles=0,
                           render_float32_max_coordinate_error_m=quantization)
            warnings.add('基于 GLB 的导出拓扑预览，不是 FBX 回读验收；实体显示仅为多边形光栅化')
            if quantization:
                warnings.add(f'预览新增顶点使用 float32：最大局部坐标舍入 {quantization:g} m')
        if fallback:
            # Say what the view actually is. Counting a fallback geometry's plain
            # triangles as "polygons" would otherwise let the title promise a
            # layout that was never built.
            summary['polygon_fallback_geometries'] = len(fallback)
            summary['polygon_fallback_reason'] = fallback[0].polygon_fallback
            if len(fallback) == len(geometries):
                summary['preview_mode'] = 'full_mesh'
                summary['polygon_mode'] = 'triangles'
        return PreviewGeometry(geometries, instances, scene.nodes, summary, sorted(warnings),
                               np.asarray(instance_bounds))
    finally:
        scene.close()
