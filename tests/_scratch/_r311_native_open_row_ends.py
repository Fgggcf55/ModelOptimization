"""Complete the native row positions on open CAD boundaries, retaining every rail anchor."""
import argparse
from pathlib import Path

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.TopoDS import TopoDS
from shapely import union_all
from shapely.geometry import Polygon

import _r196_trim_grid as grid
from _r220_boundary_strips import boundary_incidence
from _r230_root_strips import export_and_compare, load_prior
from _r238_rail_cells import follow_rail
from _r251_native_long_rail import monotone_rail
from _r310_local_row_parameters import row_layout, row_position


def relocate(xyz, rows, owners, face, key):
    users = {i for i, (_, _, _, loops, _) in enumerate(grid.faces, 1)
             if any(k == key for loop in loops for k, _ in loop)}
    assert users == {face}, (key, users)
    surface, bounds, *_ = grid.faces[face - 1]
    center, (u_roots, v_roots) = row_layout(surface, bounds)
    group = [r for r, o in zip(rows, owners) if o + 1 == face]
    edge = BRepAdaptor_Curve(TopoDS.Edge_s(grid.edges.FindKey(key)))
    chain, ts, _ = monotone_rail(xyz, group, key, edge)
    coords, = grid.C._surface_uv(surface, bounds, [xyz[chain]])
    values = np.asarray(coords)[:, 1]
    sign = np.sign(values[-1] - values[0])
    assert np.all(sign * np.diff(values) > 0)
    adjustments = {}
    for i, (vertex, (u, v)) in enumerate(zip(chain, coords)):
        if i in (0, len(chain) - 1) or u >= u_roots[-2] - 1e-7:
            continue
        target = row_position(center, v_roots, v)
        if abs(target - v) <= 1e-7:
            continue
        assert all(vertex not in row for row, o in zip(rows, owners) if o + 1 != face)
        lo, hi = ts[0], ts[-1]
        for _ in range(40):
            t = (lo + hi) * .5
            point = edge.Value(t).Coord()
            projected, = grid.C._surface_uv(surface, bounds, [[point]])
            offset = projected[0][1] - target
            if sign * offset < 0:
                lo = t
            else:
                hi = t
        assert abs(offset) < 1e-8
        adjustments[vertex] = (t, point)
    assert adjustments
    poses = {v: t for v, t in zip(chain, ts)}
    for v, (t, point) in adjustments.items():
        poses[v] = t
        xyz[v] = point
    new_chain = sorted(chain, key=poses.get)
    assert np.min(np.diff([poses[v] for v in new_chain])) > 1e-9
    order = {v: i for i, v in enumerate(new_chain)}
    new_group = [follow_rail(row, order, new_chain) for row in group]
    assert all(len(r) >= 3 for r in new_group)
    uv = grid.C._surface_uv(surface, bounds, [xyz[r] for r in new_group])
    patches = [Polygon(r) for r in uv]
    assert all(p.is_valid and p.area > 0 for p in patches)
    assert abs(sum(p.area for p in patches) / union_all(patches).area - 1) < 1e-8
    it = iter(new_group)
    print(f'Face {face}: edge {key} has one CAD face; {len(adjustments)} row ends moved along the curve, '
          f'{len(chain)-len(adjustments)} anchors fixed, 0 new boundary points')
    return [next(it) if o + 1 == face else row for row, o in zip(rows, owners)]


def run(prior, output, round_number=311):
    xyz, rows, owners = load_prior(prior)
    before = [xyz[r].copy() for r in rows]
    for f, key in ((24, 79), (25, 90)):
        rows = relocate(xyz, rows, owners, f, key)
    export_and_compare(output, prior, round_number, xyz, rows, owners, before, owners, {},
                       score_faces=(24, 25, 10, 1, 5, 7), patch_faces=(24, 25), error_face=24)
    path = output / f'hull4-r{round_number}-ngons.fbx'
    for f in range(1, len(grid.faces) + 1):
        old = boundary_incidence(prior, owners, f)
        new = boundary_incidence(path, owners, f)
        if f in (24, 25):
            assert len(old) == len(new)
            assert {k: v for k, v in old.items() if v != (0, 0)} == {k: v for k, v in new.items() if v != (0, 0)}
        else:
            assert old == new
    print('Verified every original shared boundary segment and all 31 incidence states')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('prior', type=Path)
    args = parser.parse_args()
    run(args.prior, args.output)
