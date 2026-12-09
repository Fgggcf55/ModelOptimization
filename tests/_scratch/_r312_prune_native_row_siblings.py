"""Rejoin sibling horizontal cells when their parent meets the frozen clipped-net angle."""
import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np
from shapely.geometry import Polygon

import _r196_trim_grid as grid
from _r220_boundary_strips import boundary, boundary_incidence
from _r230_root_strips import export_and_compare, load_prior
from _r310_local_row_parameters import row_layout


def sibling_depth(low, cut, high, roots):
    i = np.searchsorted(roots, cut) - 1
    if not 0 <= i < len(roots) - 1:
        return None
    fractions = (np.array([low, cut, high]) - roots[i]) / (roots[i + 1] - roots[i])
    for depth in range(1, 9):
        scaled = fractions * 2**depth
        sites = np.rint(scaled).astype(int)
        if (np.max(abs(scaled - sites)) < 2e-4 and sites[0] >= 0 and sites[-1] <= 2**depth and
                sites[1] % 2 == 1 and np.all(np.diff(sites) == 1)):
            return depth
    return None


def outline(left, right):
    border = boundary([left, right])
    steps = dict(border)
    assert len(steps) == len(border) and set(steps) == set(steps.values())
    start = next(v for v in left if v in steps)
    row = [start]
    while steps[row[-1]] != start:
        row.append(steps[row[-1]])
        assert len(row) <= len(border)
    assert len(row) == len(border)
    return row


def prune(xyz, group, face):
    surface, bounds, *_ = grid.faces[face - 1]
    _, (ur, vr) = row_layout(surface, bounds)
    surface_net = surface.Surface().Surface().Copy()
    surface_net.ExchangeUV()
    v0, v1, u0, u1 = surface_net.Bounds()
    rings = grid.C._surface_uv(surface, bounds, [xyz[r] for r in group])
    uv = {v: p for row, ring in zip(group, rings) for v, p in zip(row, ring)}
    shapes = [Polygon(p) for p in rings]
    incident = defaultdict(list)
    for i, row in enumerate(group):
        for a, b in zip(row, np.roll(row, -1)):
            incident[tuple(sorted((a, b)))].append(i)
    candidates = []
    for (a, b), pair in incident.items():
        if len(pair) != 2:
            continue
        i, j = pair
        u, v = uv[a]
        other_u, other_v = uv[b]
        if abs(v - other_v) > 1e-6 or max(u, other_u) >= ur[-2] - 1e-7:
            continue
        left, right = (np.asarray(shapes[k].bounds) for k in pair)
        us = left[[0, 2]]
        if np.max(abs(us - right[[0, 2]])) > 1e-6:
            continue
        lo, hi = min(left[1], right[1]), max(left[3], right[3])
        depth = sibling_depth(lo, (other_v + v) * .5, hi, vr)
        if depth is None:
            continue
        angle = grid.C._clipped_net_angle(surface_net, max(v0, lo), min(hi, v1), max(us[0], u0), min(us[1], u1))
        if angle is not None and angle <= grid.policy[0]:
            candidates.append((-depth, angle, i, j))
    result = dict(enumerate(group))
    used = set()
    for level, angle, i, j in sorted(candidates):
        if i in used or j in used:
            continue
        row = outline(result[i], result[j])
        merged = Polygon([uv[v] for v in row])
        assert merged.is_valid and merged.symmetric_difference(shapes[i].union(shapes[j])).area < 1e-9
        result[i] = row
        del result[j]
        used.update((i, j))
        print(f'Face {face}: cells {i}/{j}, dyadic depth {-level}, parent CAD turn {angle:.4f} deg')
    assert used
    cells = list(result.values())
    assert boundary(group) == boundary(cells)
    return cells


def run(prior, output, round_number=312, *, merge=prune):
    xyz, rows, owners = load_prior(prior)
    before = [xyz[r] for r in rows]
    labels = owners.copy()
    for face in (24, 25):
        ids = np.flatnonzero(labels == face - 1)
        cells = merge(xyz, [rows[i] for i in ids], face)
        rows = [r for r, o in zip(rows, labels) if o + 1 != face]
        rows[ids[0]:ids[0]] = cells
        labels = np.insert(labels[labels != face - 1], ids[0], [face - 1] * len(cells))
        print(f'Face {face}: {len(ids)} -> {len(cells)} cells, 0 moved or new points')
    export_and_compare(output, prior, round_number, xyz, rows, labels, before, owners, {},
                       score_faces=(24, 25, 10, 1, 5, 7), patch_faces=(24, 25), error_face=24)
    path = output / f'hull4-r{round_number}-ngons.fbx'
    for face in range(1, len(grid.faces) + 1):
        assert boundary_incidence(prior, owners, face) == boundary_incidence(path, labels, face)
    print('Verified all 31 original boundary incidences')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('prior', type=Path)
    args = parser.parse_args()
    run(args.prior, args.output)
