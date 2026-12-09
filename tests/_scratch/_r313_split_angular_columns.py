"""Split an unclipped primary column cell when its native U control-net turn exceeds policy."""
import argparse
from pathlib import Path

import numpy as np
from shapely.geometry import Polygon

import _r196_trim_grid as grid
from _r220_boundary_strips import boundary, boundary_incidence
from _r230_root_strips import export_and_compare, load_prior
from _r231_insert_stations import split_outer_loop
from _r298_rectangular_cad_grid import expand
from _r310_local_row_parameters import row_layout


def endpoint(points, row, ring, u, v, surface, splits):
    for vertex, (x, y) in zip(row, ring):
        if abs(x - u) < 1e-7 and abs(y - v) < 1e-7:
            return vertex
    support = [(a, b) for a, b, p, q in zip(row, np.roll(row, -1), ring, np.roll(ring, -1, axis=0))
               if max(abs(p[1] - v), abs(q[1] - v)) < 1e-6 and min(p[0], q[0]) < u < max(p[0], q[0])]
    edge, = support
    key = tuple(sorted(edge))
    point = np.asarray(surface.Value(u, v).Coord())
    if key in splits:
        index = splits[key]
        assert np.linalg.norm(points[index] - point) < 1e-3
        return index
    index = len(points)
    points.append(point)
    splits[key] = index
    return index


def select(points, rows, owners, face, splits):
    surface, bounds, *_ = grid.faces[face - 1]
    _, (ur, _) = row_layout(surface, bounds)
    net = surface.Surface().Surface()
    u0, u1, v0, v1 = net.Bounds()
    ids = np.flatnonzero(owners == face - 1)
    contours = grid.C._surface_uv(surface, bounds, [[points[v] for v in rows[i]] for i in ids])
    plans = {}
    for i, ring in zip(ids, contours):
        poly = Polygon(ring)
        u, v, w, t = poly.bounds
        l, h = (int(np.argmin(abs(ur - x))) for x in (u, w))
        if h != l + 1 or h == len(ur) - 1 or max(abs(u - ur[l]), abs(w - ur[h])) > 1e-5:
            continue
        if abs(poly.area / ((w-u)*(t-v)) - 1) > 1e-4:
            continue
        angle = grid.C._clipped_net_angle(net, max(u, u0), min(w, u1), max(v, v0), min(t, v1))
        if angle is None or angle <= grid.policy[0]:
            continue
        mid = (ur[l] + ur[h]) * .5
        plans[i] = tuple(endpoint(points, rows[i], ring, mid, y, surface, splits) for y in (v, t))
        print(f'Face {face}, primary U span {l}, native V {v:.5f}..{t:.5f}, CAD U turn {angle:.4f} deg')
    assert plans
    return plans


def run(prior, output, round_number=313):
    xyz, rows, owners = load_prior(prior)
    points = list(xyz)
    splits = {}
    plans = {}
    for face in (24, 25):
        plans.update(select(points, rows, owners, face, splits))
    inserts = {side: [i] for (a, b), i in splits.items() for side in ((a, b), (b, a))}
    expanded = expand(rows, inserts)
    final, labels = [], []
    for i, row in enumerate(expanded):
        cells = split_outer_loop([row], [plans[i]]) if i in plans else [row]
        final.extend(cells)
        labels.extend([owners[i]] * len(cells))
    points, labels = np.asarray(points), np.asarray(labels)
    for f in (24, 25):
        group = [r for r, o in zip(final, labels) if o + 1 == f]
        patches = [Polygon(q) for q in grid.C._surface_uv(*grid.faces[f-1][:2], [points[r] for r in group])]
        assert all(p.is_valid and p.area > 0 for p in patches)
        rim = boundary([r for r, o in zip(rows, owners) if o + 1 == f])
        added_rim = sum(tuple(sorted(e)) in splits for e in rim)
        print(f'Face {f}: {sum(owners==f-1)} -> {len(group)} cells, {added_rim} new boundary points')
    print(f'{len(points)-len(xyz)} new controls; original positions unchanged')
    export_and_compare(output, prior, round_number, points, final, labels, [xyz[r] for r in rows], owners, {},
                       score_faces=(24, 25, 10, 1, 5, 7), patch_faces=(24, 25), error_face=24)
    path = output / f'hull4-r{round_number}-ngons.fbx'
    for f in range(1, len(grid.faces) + 1):
        old = boundary_incidence(prior, owners, f)
        actual = boundary_incidence(path, labels, f)
        if old is None:
            assert actual is None
            continue
        expected = {}
        for (a, b), counts in old.items():
            chain = [a, *inserts.get((a, b), ()), b]
            expected.update(dict.fromkeys(zip(chain, chain[1:]), counts))
        assert actual == expected, f
    print('Verified all 31 rim incidences, including both sides of each split segment')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('prior', type=Path)
    args = parser.parse_args()
    run(args.prior, args.output)
