"""Spend fewer triangles on small, highly tessellated CAD details.

This stage receives the ordinary budgeted mesh. It only rewrites selected
triangle islands. An attached island has a fixed interface with its host.
All candidate vertices reference the position/normal arrays of that mesh.
"""
import math
import numpy as np

# Body diagonals alone overestimate the visual scale of long, thin profiles.
# Use both surface area and span when finding a local feature on a body.
SUPPORT_DIRECTIONS = np.array([
    (1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 0), (1, -1, 0),
    (0, 1, 1), (0, 1, -1), (1, 0, 1), (1, 0, -1),
    (1, 1, 1), (1, 1, -1), (1, -1, 1), (-1, 1, 1)], dtype=float)


def empty_counts():
    return {'attached_regions': 0, 'attached_triangles_removed': 0,
            'small_components': 0, 'small_component_triangles_removed': 0}


def instance_references(scene, active, largest_island):
    """Use the largest individual part at assembly scale as a size reference.

    First order possible leaders by an upper bound. Only inspect actual
    connectivity of a primitive that could still be the largest. A translated
    assembly or a primitive containing distant disconnected items must not
    inflate the size. Include other material primitives of the same mesh.
    """
    meshes = scene.data['meshes']
    triangle_primitives = [(mi, p) for mi in active for p in meshes[mi]['primitives']
                           if p.get('mode', 4) == 4]
    if len(triangle_primitives) < 2:
        return {}

    stretches = {}
    max_scales = {}
    for node, _, world in scene.walk():
        mi = scene.nodes[node].get('mesh')
        if mi not in active:
            continue
        # Polar stretch discards rigid rotation and translation but retains
        # shear and directional scaling when measuring the reference part.
        _, scales, axes = np.linalg.svd(world[:3, :3])
        if scales[0] <= 0:
            continue
        max_scales[mi] = max(max_scales.get(mi, 0.), float(scales[0]))
        if np.allclose(scales, scales[0], rtol=1e-9, atol=0):
            stretch = np.eye(3) * scales[0]
        else:
            stretch = (axes.T * scales) @ axes
        stretches.setdefault(mi, {})[stretch.tobytes()] = stretch

    candidates = []
    for mi, primitive in triangle_primitives:
        accessor = primitive['attributes']['POSITION']
        meta = scene.data['accessors'][accessor]
        if 'max' in meta and 'min' in meta:
            extent = np.subtract(meta['max'], meta['min'])
        else:
            points = scene.accessor(accessor)
            if not len(points):
                continue
            extent = np.ptp(points.astype(float), axis=0)
        for stretch in stretches.get(mi, {}).values():
            bound = np.linalg.norm(np.abs(stretch) @ extent)
            candidates.append((bound, primitive, stretch))
    largest = 0.
    for bound, primitive, stretch in sorted(candidates, key=lambda entry: -entry[0]):
        if bound <= largest * (1 + 1e-10):
            break
        largest = max(largest, largest_island(scene, primitive, stretch))
    # Use the biggest occurrence of a reused definition; a miniature instance
    # must never coarsen another occurrence viewed at full size.
    return {mi: largest/scale for mi, scale in max_scales.items()}


def _regions(faces):
    """Edge-connected triangle sets; two features that meet at a point stay separate."""
    nfaces = len(faces)
    edges = np.sort(faces[:, ((0, 1), (1, 2), (2, 0))], axis=2).reshape(-1, 2)
    stride = int(faces.max()) + 1
    keys = edges[:, 0] * stride + edges[:, 1]
    order = np.argsort(keys, kind='stable')
    same = keys[order[:-1]] == keys[order[1:]]
    a, b = order[:-1][same]//3, order[1:][same]//3
    parent = np.arange(nfaces)
    while len(a):
        pa, pb = parent[a], parent[b]
        if np.array_equal(pa, pb):
            break
        np.minimum.at(parent, np.maximum(pa, pb), np.minimum(pa, pb))
        while np.any(parent[parent] != parent):
            parent = parent[parent]
    order = np.argsort(parent, kind='stable')
    return np.split(order, np.flatnonzero(np.diff(parent[order]))+1)


def _signature(faces, npoints):
    """Directed physical boundary, Euler characteristic and manifold edge incidence."""
    edges = faces[:, ((0, 1), (1, 2), (2, 0))].reshape(-1, 2)
    low, high = np.minimum(edges[:, 0], edges[:, 1]), np.maximum(edges[:, 0], edges[:, 1])
    keys = low * npoints + high
    unique, first, inverse, counts = np.unique(keys, return_index=True, return_inverse=True, return_counts=True)
    direction = np.where(edges[:, 0] == low, 1, -1)
    winding = np.bincount(inverse, weights=direction)
    if np.any(counts > 2) or np.any((counts == 2) & (winding != 0)):
        return None
    boundary = unique[counts == 1]
    directed = boundary * direction[first[counts == 1]]
    chi = len(np.unique(faces)) - len(unique) + len(faces)
    return directed, chi


def _boundary_loops(directed, count):
    """Decode the oriented boundary of a disk or an annulus."""
    if not 5 <= len(directed) <= 256:
        return []
    lo, hi = np.divmod(np.abs(directed), count)
    a = np.where(directed > 0, lo, hi)
    b = np.where(directed > 0, hi, lo)
    if len(np.unique(a)) != len(a) or not np.array_equal(np.sort(a), np.sort(b)):
        return []
    successor = dict(zip(a.tolist(), b.tolist()))
    loops = []
    while successor:
        start = next(iter(successor))
        path = [start]
        v = successor.pop(start)
        while v != start:
            path.append(v)
            v = successor.pop(v)
        if len(path) < 5 or len(loops) == 2:
            return []
        loops.append(np.asarray(path))
    return loops


def _profile_anchors(xyz, directed, strength):
    """Keep a coarse land at the bore and floor of a small rotational feature.

    Fit the two-dimensional opening in its own plane. Coaxial samples on the
    floor and at significant changes of slope retain a few angular witnesses.
    Dense intermediate steps can still collapse.
    """
    loops = _boundary_loops(directed, len(xyz))
    if not loops:
        return []
    rim = max(loops, key=lambda loop: np.linalg.norm(np.ptp(xyz[loop], axis=0)))
    center = xyz[rim].mean(axis=0)
    centered = xyz - center
    _, _, axes = np.linalg.svd(centered[rim], full_matrices=False)
    xy = centered @ axes[:2].T
    height = centered @ axes[2]
    # Solve for the circle center without assuming equiangular tessellation.
    uv = xy[rim]
    fit = np.linalg.lstsq(np.column_stack((2*uv, np.ones(len(uv)))),
                          np.einsum('ij,ij->i', uv, uv), rcond=None)[0]
    xy -= fit[:2]
    radius = np.linalg.norm(xy, axis=1)
    outer = float(np.mean(radius[rim]))
    if outer <= 0 or np.ptp(height) < .12*outer:
        return []
    angle = np.arctan2(xy[:, 1], xy[:, 0])

    def is_ring(ids):
        r = radius[ids]
        theta = np.sort(angle[ids])
        return (len(ids) >= 5 and np.ptp(height[ids]) < outer*.006
                and np.ptp(r) < max(outer*.025, .10*r.mean())
                and np.diff(np.r_[theta, theta[0]+2*math.pi]).max() < 2.1)

    if not all(is_ring(loop) for loop in loops):
        return []
    order = np.argsort(height)
    levels = np.split(order, np.flatnonzero(np.diff(height[order]) > outer*.004)+1)
    if len(levels) > 64:
        return []
    profile = []
    for level in levels:
        order_r = level[np.argsort(radius[level])]
        circles = np.split(order_r, np.flatnonzero(np.diff(radius[order_r]) > outer*.04)+1)
        candidates = [ids for ids in circles if is_ring(ids)]
        if candidates:
            # At an abrupt land, favor the densely sampled ring at that depth.
            ids = max(candidates, key=len)
            profile.append((float(np.mean(height[ids])), float(np.mean(radius[ids])), ids))
    if len(profile) < 2 or profile[-1][0]-profile[0][0] < .12*outer:
        return []
    if max(profile[0][0]-height.min(), height.max()-profile[-1][0]) > outer*.10:
        return []
    # Reduce the axial silhouette (depth, radius), then constrain sparse
    # circular samples only on the surviving cross sections.
    curve = np.array([(h, r) for h, r, _ in profile])
    select = {0, len(curve)-1}
    segments = [(0, len(curve)-1)]
    tolerance = outer*(.045+.10*strength)
    while segments:
        first, last = segments.pop()
        if last <= first+1:
            continue
        v = curve[last]-curve[first]
        q = curve[first+1:last]-curve[first]
        dist = np.abs(q[:, 0]*v[1] - q[:, 1]*v[0]) / np.linalg.norm(v)
        i = int(np.argmax(dist))
        if dist[i] > tolerance:
            at = first+1+i
            select.add(at)
            segments.extend(((first, at), (at, last)))
    fixed = []
    for i in sorted(select):
        ids = profile[i][2]
        samples = 6
        rays = np.arange(samples)*2*math.pi/samples
        nearest = np.argmax(np.cos(angle[ids, None]-rays), axis=0)
        fixed.extend(ids[nearest])
    return np.unique(fixed)


def _measures(xyz, faces):
    a, b, c = xyz[faces].transpose(1, 0, 2)
    cross = np.cross(b-a, c-a)
    areas = np.linalg.norm(cross, axis=1)
    return areas, float(np.einsum('ij,ij->', a, cross)/6.)


def same_surface_boundary(before, after, npoints):
    old = _signature(before, npoints)
    new = _signature(after, npoints)
    return (old is not None and new is not None and old[1] == new[1]
            and np.array_equal(old[0], new[0]) and len(_regions(after)) == 1)


def _reduce_region(points, faces, normals, external_locks, strength, host_span, native, attached):
    vertex, sub = np.unique(faces, return_inverse=True)
    sub = sub.reshape(-1, 3)
    p = points[vertex]
    physical, mapping = np.unique(p, axis=0, return_inverse=True)
    extent = np.ptp(physical.astype(float), axis=0)
    span = float(np.linalg.norm(extent))
    if span <= 0:
        return None
    npoints = len(physical)
    before = _signature(mapping[sub], npoints)
    if before is None:
        return None
    boundary, chi = before
    interface = np.abs(boundary)
    rim = np.union1d(interface//npoints, interface%npoints)
    locked = np.isin(mapping, rim) | external_locks[vertex]
    if locked.all():
        return None
    if attached and len(rim) < 3:
        return None
    normal = None if normals is None else normals[vertex]
    xyz = physical.astype(float) - physical.mean(axis=0, dtype=float)
    if attached and len(boundary):
        anchors = _profile_anchors(xyz, boundary, strength)
        if len(anchors):
            locked |= np.isin(mapping, anchors)
    old_area, volume0 = _measures(xyz, mapping[sub])
    total_area = float(old_area.sum())
    if total_area <= 0:
        return None
    closed = len(boundary) == 0
    # For an open manifold disk/annulus the immutable rims impose a genuine
    # combinatorial floor (F = B + 2*I - 2*chi).
    floor = max(4 if closed else 1, len(boundary) - 2*chi)
    budget = max(floor, math.ceil(len(sub)*(1. - strength*.91)))
    if budget >= len(sub)-1:
        return None
    seen = set()
    for fraction in (0., .35, .65):
        target = max(budget, math.ceil(budget + fraction*(len(sub)-budget)))
        if target in seen:
            continue
        seen.add(target)
        error_limit = .018 + strength*.14
        out, error = native.simplify_indices(p, sub, normal, target, max_error=error_limit,
            lock_border=False, permissive=True, normal_weight=.09-.075*strength,
            vertex_locks=locked)
        if not math.isfinite(error) or not 0 <= error <= error_limit+1e-7:
            continue
        out = np.asarray(out)
        if (out.ndim != 2 or out.shape[1] != 3 or len(out) == 0 or len(out) >= len(sub)-1
                or out.min() < 0 or out.max() >= len(vertex)):
            continue
        f = mapping[out]
        after = _signature(f, npoints)
        if after is None or after[1] != chi or not np.array_equal(after[0], boundary):
            continue
        if len(_regions(f)) != 1:
            continue
        used = np.unique(f)
        if not np.isin(np.unique(mapping[locked]), used).all():
            continue
        areas, volume = _measures(xyz, f)
        if np.any(areas <= 0) or abs(areas.sum()/total_area-1) > .025+.20*strength:
            continue
        if closed:
            if abs(volume0) > max(span**3*1e-10, 1e-30) and abs(volume/volume0-1) > .035+.14*strength:
                continue
            delta = np.maximum(xyz[used].min(0)-xyz.min(0), xyz.max(0)-xyz[used].max(0))
            if np.any(delta > np.maximum(extent*(.012+.045*strength), span*.002)):
                continue
        elif abs(volume-volume0) > .5*total_area*min(.075*span, .005*host_span)*strength:
            continue
        return vertex[out]
    return None


def refine(points, triangles, normals, material_locks, ratio, reference_span, native):
    """Reduce attached details and tiny standalone parts. Keep all other face indices."""
    info = empty_counts()
    if ratio >= 1 or len(triangles) < 8:
        return triangles, info
    faces = np.asarray(triangles, dtype=np.int64)
    xyz, physical_map = np.unique(points, axis=0, return_inverse=True)
    diagonal = float(np.linalg.norm(np.ptp(xyz.astype(float), axis=0)))
    if diagonal <= 0:
        return triangles, info
    strength = (1 - ratio)**1.25

    # Give a tiny component a budget in assembly space rather than solely
    # in its own coordinates. A shared mesh keeps one common definition.
    relative_size = diagonal / reference_span if reference_span > 0 else 1.
    small_weight = float(np.clip((.12 - relative_size)/.10, 0., 1.))
    if small_weight > 0 and len(faces) >= 16:
        result = _reduce_region(points, faces, normals, material_locks, strength*small_weight,
                                diagonal, native, attached=False)
        if result is not None:
            info['small_components'] = 1
            info['small_component_triangles_removed'] = len(faces) - len(result)
            faces = result

    physical_faces = physical_map[faces]
    coordinates = xyz[physical_faces].astype(float)
    edges = coordinates - np.roll(coordinates, -1, axis=1)
    squared = np.einsum('ijk,ijk->ij', edges, edges)
    area = np.linalg.norm(np.cross(edges[:, 0], edges[:, 1]), axis=1).sum() * .5
    host_span = min(diagonal, math.sqrt(area))
    if host_span <= 0:
        return faces, info
    max_edge = (.03 + .065*strength)*host_span
    seeds = np.flatnonzero(squared.max(axis=1) <= max_edge**2)
    if len(seeds) < 6 or len(seeds) == len(faces):
        return faces, info

    # A few witnesses keep the external silhouette in diagonal views without
    # pinning every vertex on a flat outer plane.
    projections = xyz @ SUPPORT_DIRECTIONS.T
    poles = np.union1d(np.argmin(projections, axis=0), np.argmax(projections, axis=0))
    locks = material_locks | np.isin(physical_map, poles)
    keep = np.ones(len(faces), dtype=bool)
    patches = []
    for group in _regions(physical_faces[seeds]):
        if len(group) < 6:
            continue
        rows = seeds[group]
        patch = faces[rows]
        vertices = points[np.unique(patch)].astype(float)
        patch_span = float(np.linalg.norm(np.ptp(vertices, axis=0)))
        if patch_span > (.07 + .165*strength)*host_span:
            continue
        result = _reduce_region(points, patch, normals, locks, strength, host_span, native, attached=True)
        if result is None:
            continue
        patches.append(result)
        keep[rows] = False
        info['attached_regions'] += 1
        info['attached_triangles_removed'] += len(patch) - len(result)
    if patches:
        faces = np.concatenate([faces[keep], *patches])
    return faces, info
