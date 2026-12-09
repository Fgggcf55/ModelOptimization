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


def run(prior, output):
    points, rows, owners = load_prior(prior)
    face = 7
    selected = np.flatnonzero(owners == face - 1)
    old = [rows[i] for i in selected]
    rails = (16, 1)
    for key in rails:
        edge = TopoDS.Edge_s(grid.edges.FindKey(key))
        chain, *_ = curve_chain(points, old, edge)
        verify(rows, points, owners, {key: (CurveSync(key).faces, points[chain])})

    xyz, chords, inserts, expected = insert_rails(points, rows, owners, 14, face=face, rails=rails)
    expanded = [[v for a,b in zip(row, np.roll(row, -1)) for v in (a, *inserts.get((a,b), ()))] for row in rows]
    source = [expanded[i] for i in selected]
    cells = split_outer_loop(source, chords)
    assert len(cells) == 14
    surface, bounds, *_ = grid.faces[face - 1]
    uv = grid.C._surface_uv(surface, bounds, [xyz[r] for r in cells])
    polygons = [Polygon(coords) for coords in uv]
    assert all(p.is_valid and p.area > 0 for p in polygons)
    assert abs(sum(p.area for p in polygons) - union_all(polygons).area) < 1e-8
    assert boundary(source) == boundary(cells)
    for coords in grid.C._surface_uv(surface, bounds, [xyz[[a,b]] for a,b in chords]):
        assert abs(coords[0][0] - coords[1][0]) < 1e-7
        assert abs(coords[0][1] - coords[1][1]) > .9
    np.testing.assert_array_equal(points, xyz[:len(points)])
    print(f"Face 7: {len(old)} -> {len(cells)} polygons, {len(chords)} constant-U cuts, "
          f"{len(xyz) - len(points)} new shared boundary points")

    after, updated_owners = [], []
    for i, (row, owner) in enumerate(zip(expanded, owners, strict=True)):
        if owner != face - 1:
            assert [v for v in row if v < len(points)] == rows[i]
            if owner + 1 not in (1, 5):
                assert row == rows[i]
            after.append(row)
            updated_owners.append(owner)
        elif i == selected[0]:
            after.extend(cells)
            updated_owners.extend([owner] * len(cells))
    updated_owners = np.asarray(updated_owners)
    before = [points[row] for row in rows]
    export_and_compare(output, prior, 235, xyz, after, updated_owners, before, owners, expected,
                       score_faces=(7, 1, 5, 10), patch_faces=(7, 1, 5), error_face=7)
    path = output / "hull4-r235-ngons.fbx"
    for f in (1, 7, 10, 24, 25):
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
