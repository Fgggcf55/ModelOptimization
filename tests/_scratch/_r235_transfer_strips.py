"""Use the CAD root-strip layout on the opposite side of Hull4 (face 7)."""
import argparse
from pathlib import Path

import numpy as np
from OCP.TopoDS import TopoDS
from shapely.geometry import Polygon
from shapely import union_all

import _r196_trim_grid as grid
from _r201_seams import verify
from _r220_boundary_strips import boundary, boundary_incidence
from _r221_sync_curve import CurveSync, curve_chain
from _r230_root_strips import export_and_compare, load_prior
from _r231_insert_stations import insert_rails, split_outer_loop


def run(prior, output, *, face=7, rails=(16, 1), axis=0, stations_from=None, round_number=235,
        score_faces=(7, 1, 5, 10)):
    points, rows, owners = load_prior(prior)
    selected = np.flatnonzero(owners == face - 1)
    old = [rows[i] for i in selected]
    adjacent = set()
    for key in rails:
        edge = TopoDS.Edge_s(grid.edges.FindKey(key))
        chain, *_ = curve_chain(points, old, edge)
        sides = CurveSync(key).faces
        verify(rows, points, owners, {key: (sides, points[chain])})
        adjacent.update(sides)

    stations = stations_from(points, rows, owners) if stations_from else None
    count = len(stations) + 1 if stations is not None else 14
    xyz, chords, inserts, expected = insert_rails(points, rows, owners, count, face=face, rails=rails,
                                                 axis=axis, stations=stations)
    expanded = [[v for a,b in zip(row, np.roll(row, -1)) for v in (a, *inserts.get((a,b), ()))] for row in rows]
    source = [expanded[i] for i in selected]
    cells = split_outer_loop(source, chords)
    assert len(cells) == count
    surface, bounds, *_ = grid.faces[face - 1]
    uv = grid.C._surface_uv(surface, bounds, [xyz[r] for r in cells])
    polygons = [Polygon(coords) for coords in uv]
    assert all(p.is_valid and p.area > 0 for p in polygons)
    assert abs(sum(p.area for p in polygons) - union_all(polygons).area) < 1e-8
    assert boundary(source) == boundary(cells)
    for coords in grid.C._surface_uv(surface, bounds, [xyz[[a,b]] for a,b in chords]):
        assert abs(coords[0][axis] - coords[1][axis]) < 1e-7
        assert abs(coords[0][1-axis] - coords[1][1-axis]) > .9
    np.testing.assert_array_equal(points, xyz[:len(points)])
    print(f"Face {face}: {len(old)} -> {len(cells)} polygons, {len(chords)} isoparametric cuts, "
          f"{len(xyz) - len(points)} new shared boundary points")

    after, updated_owners = [], []
    for i, (row, owner) in enumerate(zip(expanded, owners, strict=True)):
        if owner != face - 1:
            assert [v for v in row if v < len(points)] == rows[i]
            if owner + 1 not in adjacent:
                assert row == rows[i]
            after.append(row)
            updated_owners.append(owner)
        elif i == selected[0]:
            after.extend(cells)
            updated_owners.extend([owner] * len(cells))
    updated_owners = np.asarray(updated_owners)
    before = [points[row] for row in rows]
    export_and_compare(output, prior, round_number, xyz, after, updated_owners, before, owners, expected,
                       score_faces=score_faces, patch_faces=sorted(adjacent), error_face=face)
    path = output / f"hull4-r{round_number}-ngons.fbx"
    for f in sorted(adjacent | {1, 7, 10, 24, 25}):
        original = boundary_incidence(prior, owners, f)
        expanded_boundary = {}
        for (a,b), incidence in original.items():
            span = [a, *inserts.get((a,b), ()), b]
            expanded_boundary.update({segment:incidence for segment in zip(span, span[1:])})
        assert boundary_incidence(path, updated_owners, f) == expanded_boundary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("prior", type=Path)
    args = parser.parse_args()
    run(args.prior, args.output)
