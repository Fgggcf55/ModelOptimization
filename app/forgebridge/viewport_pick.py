"""Pick visible mesh occurrences using the same world transforms and culling as the viewport."""
import numpy as np


BLOCK = 256


def _box_hits(bounds, origin, direction, end):
    near = np.zeros(len(bounds))
    far = np.full(len(bounds), end)
    for axis, delta in enumerate(direction):
        low, high = bounds[:, 0, axis], bounds[:, 1, axis]
        if delta == 0:
            far[(origin[axis] < low) | (origin[axis] > high)] = -1
        else:
            a, b = (low - origin[axis]) / delta, (high - origin[axis]) / delta
            near = np.maximum(near, np.minimum(a, b))
            far = np.minimum(far, np.maximum(a, b))
    ids = np.flatnonzero(near <= far)
    return ids[np.argsort(near[ids], kind='stable')], near


def _block_bounds(mesh):
    # CAD tessellators normally emit neighboring triangles in runs. Cache only
    # two corners per block and share this index across all mesh occurrences.
    if mesh.pick_bounds is None:
        bounds = []
        for start in range(0, len(mesh.triangles), BLOCK * 64):
            points = mesh.positions[mesh.triangles[start:start + BLOCK * 64]]
            first = np.arange(0, len(points), BLOCK)
            low = np.minimum.reduceat(points.min(axis=1), first, axis=0)
            high = np.maximum.reduceat(points.max(axis=1), first, axis=0)
            bounds.append(np.stack((low, high), axis=1))
        mesh.pick_bounds = np.concatenate(bounds) if bounds else np.empty((0, 2, 3))
    return mesh.pick_bounds


def _nearest(mesh, origin, direction, double_sided, end):
    blocks, near = _box_hits(_block_bounds(mesh), origin, direction, end)
    nearest = None
    triangle = None
    for block in blocks:
        if near[block] > end:
            break
        start = block * BLOCK
        vertices = mesh.positions[mesh.triangles[start:start + BLOCK]].astype(float)
        a, b, c = vertices[:, 0], vertices[:, 1], vertices[:, 2]
        e1, e2 = b - a, c - a
        p = np.cross(direction, e2)
        det = np.einsum('ij,ij->i', e1, p)
        eps = 1e-13 * np.linalg.norm(e1, axis=1) * np.linalg.norm(p, axis=1)
        valid = (np.abs(det) if double_sided else det) > eps
        inv = np.divide(1., det, out=np.zeros_like(det), where=valid)
        offset = origin - a
        u = np.einsum('ij,ij->i', offset, p) * inv
        q = np.cross(offset, e1)
        v = (q @ direction) * inv
        t = np.einsum('ij,ij->i', e2, q) * inv
        valid &= (u >= -1e-10) & (v >= -1e-10) & (u + v <= 1 + 1e-10) & (t >= 0) & (t <= end)
        if valid.any():
            picks = np.flatnonzero(valid)
            best = picks[np.argmin(t[picks])]
            end = nearest = float(t[best])
            triangle = int(start + best)
    return nearest, triangle


def _ray(scene, view_projection, width, height, x, y):
    xy = (2 * x / width - 1, 1 - 2 * y / height)
    points = np.linalg.solve(view_projection, np.array([(*xy, -1., 1.), (*xy, 1., 1.)]).T).T
    start, finish = points[:, :3] / points[:, 3:4]
    return start, finish - start


def pick_surface(scene, view_projection, width, height, x, y):
    """Nearest hit as ``(node, world_point, world_normal)``; None when nothing is hit."""
    if scene is None or width <= 0 or height <= 0 or not (0 <= x < width and 0 <= y < height):
        return None
    start, direction = _ray(scene, view_projection, width, height, x, y)
    ids, near = _box_hits(scene.instance_bounds, start, direction, 1.)
    chosen, end = None, 1.
    for i in ids:
        if near[i] > end:
            break
        instance = scene.instances[i]
        inv = np.linalg.inv(instance.matrix)
        origin = inv[:3, :3] @ start + inv[:3, 3]
        local = inv[:3, :3] @ direction
        hit, triangle = _nearest(scene.geometries[instance.geometry], origin, local,
                                 instance.double_sided, end)
        if hit is not None:
            chosen, end = (instance, triangle, origin + local * hit), hit
    if chosen is None:
        return None
    instance, triangle, point = chosen
    mesh = scene.geometries[instance.geometry]
    corners = mesh.positions[mesh.triangles[triangle]].astype(float)
    normal = np.cross(corners[1] - corners[0], corners[2] - corners[0])
    length = float(np.linalg.norm(normal))
    if length <= 0:
        return None
    normal = normal / length
    world = instance.matrix
    point_world = world[:3, :3] @ point + world[:3, 3]
    normal_world = world[:3, :3] @ normal
    normal_world = normal_world / max(float(np.linalg.norm(normal_world)), 1e-30)
    if np.dot(normal_world, direction) > 0:      # face the camera side we hit
        normal_world = -normal_world
    return instance.node, point_world, normal_world


def pick_node(scene, view_projection, width, height, x, y):
    hit = pick_surface(scene, view_projection, width, height, x, y)
    return None if hit is None else hit[0]

