"""Place horizontal strip subdivisions at native parameter fractions; keep the indexed rim fixed."""
import argparse
from pathlib import Path

import numpy as np
from OCP.GCPnts import GCPnts_AbscissaPoint
from shapely import union_all
from shapely.geometry import Polygon

import _r196_trim_grid as grid
from _r220_boundary_strips import boundary, boundary_incidence
from _r230_root_strips import export_and_compare, load_prior


def row_layout(surface, bounds):
    counts = [grid.C._axis_count(surface, bounds, axis, grid.policy, 232492) for axis in (0, 1)]
    coarse = min(counts)
    roots = []
    for axis in (0, 1):
        curve, lo, hi = grid.C._iso(surface, bounds, axis, .5)
        roots.append(grid.C._parameters(curve, coarse, lo, hi))
    return curve, roots


def row_position(curve, roots, v):
    i = np.searchsorted(roots, v) - 1
    if not 0 <= i < len(roots) - 1:
        return v
    low, high = roots[i:i + 2]
    if min(v - low, high - v) < 1e-6 * (high - low):
        return v
    fraction = GCPnts_AbscissaPoint.Length_s(curve, low, v) / GCPnts_AbscissaPoint.Length_s(curve, low, high)
    # Only a subdivision already present in the CAD split tree can move.
    for depth in range(1, 9):
        scaled = fraction * 2**depth
        if abs(scaled - round(scaled)) < 1e-5:
            return low + (high - low) * round(scaled) / 2**depth
    return v


def reposition(xyz, rows, owners, face):
    surface, bounds, *_ = grid.faces[face - 1]
    curve, (u_roots, v_roots) = row_layout(surface, bounds)
    group = [r for r, o in zip(rows, owners) if o + 1 == face]
    rim = {v for edge in boundary(group) for v in edge}
    ids = sorted({v for r in group for v in r} - rim)
    other = {v for r, o in zip(rows, owners) if o + 1 != face for v in r}
    assert not other.intersection(ids)
    uv, = grid.C._surface_uv(surface, bounds, [xyz[ids]])
    moved = []
    original = xyz.copy()
    for vertex, (u, v) in zip(ids, uv, strict=True):
        if u >= u_roots[-2] - 1e-7:
            continue
        new = row_position(curve, v_roots, v)
        if abs(new - v) > 1e-7:
            xyz[vertex] = surface.Value(u, new).Coord()
            moved.append(vertex)
    rings = grid.C._surface_uv(surface, bounds, [xyz[r] for r in group])
    patches = [Polygon(r) for r in rings]
    assert all(p.is_valid and p.area > 0 for p in patches)
    footprint = union_all(patches).area
    assert abs(sum(p.area for p in patches) / footprint - 1) < 1e-8
    assert moved
    distance = np.linalg.norm(xyz[moved] - original[moved], axis=1)
    print(f'Face {face}: {len(moved)} internal vertices shifted, maximum {max(distance):.5f} mm; '
          f'{len(rim)} rim vertices fixed; no change in final column')


def run(prior, output, round_number=310):
    xyz, rows, owners = load_prior(prior)
    before = xyz.copy()
    for face in (24, 25):
        reposition(xyz, rows, owners, face)
    export_and_compare(output, prior, round_number, xyz, rows, owners, [before[r] for r in rows], owners, {},
                       score_faces=(24, 25, 10, 1, 5, 7), patch_faces=(24, 25), error_face=24)
    path = output / f'hull4-r{round_number}-ngons.fbx'
    for f in range(1, len(grid.faces) + 1):
        assert boundary_incidence(prior, owners, f) == boundary_incidence(path, owners, f)
    print('Verified all 31 original boundary incidences')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('prior', type=Path)
    args = parser.parse_args()
    run(args.prior, args.output)
