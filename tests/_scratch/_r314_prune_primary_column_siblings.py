"""Test existing half-column splits with the native U control-net angle of the whole parent."""
import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np
from shapely.geometry import Polygon

import _r196_trim_grid as grid
from _r220_boundary_strips import boundary
from _r310_local_row_parameters import row_layout
from _r312_prune_native_row_siblings import outline, run


def prune_columns(xyz, group, face):
    surface, bounds, *_ = grid.faces[face - 1]
    _, (roots, _) = row_layout(surface, bounds)
    center, _, _ = grid.C._iso(surface, bounds, 0, .5)
    net = surface.Surface().Surface()
    u0, u1, v0, v1 = net.Bounds()
    rings = grid.C._surface_uv(surface, bounds, [xyz[r] for r in group])
    coords = {v: p for row, ring in zip(group, rings) for v, p in zip(row, ring)}
    shapes = [Polygon(p) for p in rings]
    incident = defaultdict(list)
    for i, row in enumerate(group):
        for a, b in zip(row, np.roll(row, -1)):
            incident[tuple(sorted((a, b)))].append(i)
    result = dict(enumerate(group))
    for (a, b), pair in incident.items():
        if len(pair) != 2 or abs(coords[a][0] - coords[b][0]) > 1e-6:
            continue
        i, j = pair
        left, right = (np.asarray(shapes[k].bounds) for k in pair)
        if np.max(abs(left[[1, 3]] - right[[1, 3]])) > 1e-6:
            continue
        lo, hi = min(left[0], right[0]), max(left[2], right[2])
        low, high = (int(np.argmin(abs(roots-u))) for u in (lo, hi))
        if high != low + 1 or high == len(roots)-1 or max(abs(lo-roots[low]), abs(hi-roots[high])) > 1e-5:
            continue
        arc_mid = grid.C._parameters(center, 2, lo, hi)[1]
        if min(abs(coords[a][0]-arc_mid), abs(coords[a][0]-(lo+hi)*.5)) > 1e-5:
            continue
        v, t = left[[1, 3]]
        angle = grid.C._clipped_net_angle(net, max(lo, u0), min(hi, u1), max(v, v0), min(t, v1))
        if angle is None or angle > grid.policy[0] or i not in result or j not in result:
            continue
        joined = outline(result[i], result[j])
        shape = Polygon([coords[k] for k in joined])
        assert shape.is_valid and shape.symmetric_difference(shapes[i].union(shapes[j])).area < 1e-9
        print(f'Face {face}: dissolve U divider {coords[a][0]:.6f}; parent turn {angle:.4f} deg')
        result[i] = joined
        del result[j]
    cells = list(result.values())
    assert len(cells) < len(group) and boundary(cells) == boundary(group)
    return cells


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('prior', type=Path)
    args = parser.parse_args()
    run(args.prior, args.output, round_number=314, merge=prune_columns)
