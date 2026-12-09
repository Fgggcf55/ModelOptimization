"""Refine a coarse equal-arc lattice in the direction of the local normal turn."""
import argparse
import heapq
from functools import cache
from itertools import count
from pathlib import Path

import numpy as np
from shapely import get_parts, union_all
from shapely.geometry import LineString, Point, box
from shapely.ops import polygonize

import _r196_trim_grid as grid
from _r201_seams import run


def local_turn(face, *, center_budget=False, direction_weights=None, reclip_domain=None, native_trim=None,
               probe_boundaries=False, redundant_split=None, order_merged=None):
    domain, baseline = grid.candidate(face)
    surface, bounds, *_ = grid.faces[face - 1]
    curves = []
    counts = []
    for axis in (0, 1):
        curves.append(grid.C._iso(surface, bounds, axis, 0.5))
        counts.append(grid.C._axis_count(surface, bounds, axis, grid.policy, 232492))
    coarse = min(counts)
    axes = [grid.C._parameters(curve, coarse, lo, hi) for curve, lo, hi in curves]
    weights = direction_weights(surface, bounds) if direction_weights is not None else None
    budget = len(baseline)
    if center_budget:
        fine_axes = [grid.C._parameters(curve, n, lo, hi)
                     for (curve, lo, hi), n in zip(curves, counts)]
        centers = [(np.asarray(a[:-1]) + a[1:]) / 2 for a in fine_axes]
        budget = sum(domain.covers(Point(u, v)) for u in centers[0] for v in centers[1])

    if native_trim is not None:
        domain = native_trim.domain
    tolerance = domain.area * 1e-12

    @cache
    def midpoint(axis, lo, hi):
        return grid.C._parameters(curves[axis][0], 2, lo, hi)[1]

    def normal_turn(cell, axis):
        lo = cell.bounds[:2]
        hi = cell.bounds[2:]
        worst = 0.0
        stations = np.linspace(lo[1-axis], hi[1-axis], 5)
        selected = stations if probe_boundaries else stations[1:-1]
        for fixed in selected:
            if probe_boundaries and fixed in (stations[0], stations[-1]):
                # Coincident UV edges can round to opposite sides of the trim
                # on mirrored faces. Sample the one-sided interior limit.
                uv = np.empty((5, 2))
                uv[:, axis] = np.linspace(lo[axis], hi[axis], len(uv))
                uv[:, 1-axis] = fixed
                xyz = np.array([surface.Value(*point).Coord() for point in uv])
                if np.max(np.linalg.norm(xyz - xyz[0], axis=1)) < 1e-6:
                    continue
                neighbor = stations[1] if fixed == stations[0] else stations[-2]
                fixed += (neighbor - fixed) * 1e-4
            line = [(lo[0], fixed), (hi[0], fixed)] if axis == 0 else [(fixed, lo[1]), (fixed, hi[1])]
            for span in get_parts(cell.intersection(LineString(line))):
                if span.is_empty or span.geom_type != "LineString":
                    continue
                points = np.linspace(span.coords[0], span.coords[-1], 5)
                if native_trim is not None:
                    native_trim.limit_normals(points, axis)
                _, normals = grid.C._surface_points(surface, *points.T, False)
                dot = np.einsum("ij,ij->i", normals[:-1], normals[1:])
                cross = np.linalg.norm(np.cross(normals[:-1], normals[1:]), axis=1)
                worst = max(worst, np.degrees(np.arctan2(cross, dot).sum()))
        return worst

    leaves = {}
    queue = []
    serial = count()

    def add(bounds_uv, cell):
        key = next(serial), bounds_uv
        leaves[key] = cell
        turns = [normal_turn(cell, axis) for axis in (0, 1)]
        if weights is not None:
            turns = np.multiply(turns, weights(cell))
        axis = int(np.argmax(turns))
        if turns[axis] > grid.policy[0] or (center_budget and turns[axis] > 0):
            heapq.heappush(queue, (-turns[axis], key, axis))

        return key

    terminal_merges = []
    for u, w in zip(axes[0], axes[0][1:]):
        for v, t in zip(axes[1], axes[1][1:]):
            for cell in get_parts(domain.intersection(box(u, v, w, t))):
                if cell.area > tolerance:
                    add((u, v, w, t), cell)
    while queue and len(leaves) < budget:
        _, key, axis = heapq.heappop(queue)
        cell = leaves[key]
        limits = key[1]
        mid = midpoint(axis, limits[axis], limits[axis+2])
        low, high = list(limits), list(limits)
        low[axis+2] = high[axis] = mid
        children = [(tuple(region), part) for region in (low, high)
                    for part in get_parts(cell.intersection(box(*region)))
                    if part.area > tolerance]
        if len(children) < 2 or len(leaves) - 1 + len(children) > budget:
            continue
        del leaves[key]
        child_keys = [add(region, part) for region, part in children]
        if redundant_split is not None and redundant_split(cell, axis, mid):
            terminal_merges.append((key, cell, child_keys))
    # Merge only siblings that were both leaves when refinement finished.
    final_keys = set(leaves)
    merged_cells = []
    for key, cell, child_keys in terminal_merges:
        if final_keys.issuperset(child_keys):
            for child in child_keys:
                del leaves[child]
            leaves[key] = cell
            merged_cells.append(cell)
    if reclip_domain is not None:
        # Keep every accepted R208 split. Only reclip leaf rectangles meeting
        # the changed part of the trim, so fine cells away from the pole agree.
        changed = domain.symmetric_difference(reclip_domain)
        for key in leaves:
            rectangle = box(*key[1])
            if changed.intersection(rectangle).area > tolerance:
                piece = reclip_domain.intersection(rectangle)
                assert piece.geom_type == "Polygon" and not piece.interiors
                leaves[key] = piece
        domain = reclip_domain
    # Draw shared dividers once, splitting them at all incident endpoints.
    cells = [p for p in polygonize(union_all([p.boundary for p in leaves.values()]))
             if p.area > tolerance and domain.covers(p.representative_point())]
    assert len(cells) == len(leaves)
    assert union_all(cells).symmetric_difference(domain).area < 100 * tolerance
    assert abs(sum(cell.area for cell in cells) - domain.area) < 100 * tolerance
    if order_merged is not None:
        # Polygonization inserts adjacent T-junctions into the surviving rings.
        # Match the region, not the pre-polygonization sequence of vertices.
        for merged in merged_cells:
            index, = [i for i, polygon in enumerate(cells) if polygon.equals(merged)]
            cells[index] = order_merged(cells[index], native_trim, grid.faces[face - 1][2])
    print(face, "base axis intervals", coarse, "polygons", len(cells), "cap", budget)
    return cells


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    run(parser.parse_args().output, round_number=206, cell_builder=local_turn)
