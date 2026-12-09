"""Dissolve passive native-row midpoints across a full primary U span after a split disappears."""
import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np
from shapely.geometry import Polygon

import _r196_trim_grid as grid
from _r220_boundary_strips import boundary
from _r310_local_row_parameters import row_layout
from _r312_prune_native_row_siblings import run


def clean(xyz, group, face):
    surface, bounds, *_ = grid.faces[face - 1]
    _, (roots, _) = row_layout(surface, bounds)
    rim = {vertex for pair in boundary(group) for vertex in pair}
    rings = grid.C._surface_uv(surface, bounds, [xyz[r] for r in group])
    uv = {v: p for row, ring in zip(group, rings) for v, p in zip(row, ring)}
    neighbors, incident = defaultdict(set), defaultdict(list)
    for i, row in enumerate(group):
        for prev, v, nxt in zip(np.roll(row, 1), row, np.roll(row, -1)):
            neighbors[v].update((prev, nxt))
            incident[v].append(i)
    removed = set()
    for v, near in neighbors.items():
        if v in rim or len(near) != 2 or len(incident[v]) != 2:
            continue
        a, b = sorted(near, key=lambda w: uv[w][0])
        low, high = (int(np.argmin(abs(roots - uv[w][0]))) for w in (a,b))
        if high != low + 1 or high == len(roots)-1:
            continue
        if max(abs(roots[low]-uv[a][0]), abs(roots[high]-uv[b][0])) > 1e-5:
            continue
        if not (uv[a][0] < uv[v][0] < uv[b][0]) or max(abs(uv[k][1] - uv[v][1]) for k in near) > 1e-6:
            continue
        assert all(len(group[i]) > 3 for i in incident[v])
        removed.add(v)
    assert removed
    result = [[v for v in row if v not in removed] for row in group]
    for old, new in zip(rings, result):
        patch = Polygon([uv[v] for v in new])
        assert patch.is_valid and patch.symmetric_difference(Polygon(old)).area < 1e-8
    assert boundary(group) == boundary(result)
    print(f'Face {face}: dissolved {len(removed)} passive interior row controls; '
          f'unchanged polygon count, indices removed from both incident loops')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('prior', type=Path)
    args = parser.parse_args()
    run(args.prior, args.output, round_number=315, merge=clean)
