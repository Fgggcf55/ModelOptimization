"""Synchronize face 2 and face 8 along their native long edge, preserving both sets of strip ends."""
import argparse
from pathlib import Path

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.TopoDS import TopoDS
from shapely.geometry import Polygon
from shapely import union_all

import _r196_trim_grid as grid
from _r220_boundary_strips import boundary_incidence, edge_uses
from _r221_sync_curve import CurveSync, curve_chain
from _r230_root_strips import export_and_compare, load_prior
from _r241_order_controls import curve_stations
from _r248_face_eight import rim


def monotone_rail(points, rows, key, curve):
    cycle = rim(rows)
    a, b = [int(np.argmin(np.linalg.norm(points[cycle] - curve.Value(t).Coord(), axis=1)))
            for t in (curve.FirstParameter(), curve.LastParameter())]
    paths = []
    for direction in (1, -1):
        chain = [cycle[(a + direction*i) % len(cycle)]
                 for i in range((direction * (b-a)) % len(cycle) + 1)]
        ts, distance = curve_stations(key, points[chain])
        paths.append((max(distance), chain, ts))
    (error, chain, ts), other = sorted(paths, key=lambda p: p[0])
    assert error < .1 * other[0] and np.all(np.diff(ts) > 1e-9)
    return chain, ts, error


def run(prior, output, *, key=5, round_number=251, score_faces=(8, 2, 7, 1, 10),
        other_edges=(19, 10, 1, 3, 14, 16, 7)):
    points, rows, owners = load_prior(prior)
    original = points.copy()
    before = [original[row] for row in rows]
    sync = CurveSync(key)
    edge = TopoDS.Edge_s(grid.edges.FindKey(key))
    curve = BRepAdaptor_Curve(edge)
    paths = {}
    for face in sorted(sync.faces):
        group = [r for r, o in zip(rows, owners, strict=True) if o+1 == face]
        chain, ts, error = monotone_rail(original, group, key, curve)
        paths[face] = chain
        interior = set(chain[1:-1])
        assert all(not interior.intersection(r) for r,o in zip(rows, owners, strict=True) if o+1 not in sync.faces)
        points[chain[1:-1]] = [curve.Value(t).Coord() for t in ts[1:-1]]
        print(f"Face {face} edge {key}: {len(chain)-1} initial segments, max CAD residual {error:.6f} mm")
    assert len({(p[0],p[-1]) for p in paths.values()}) == 1
    revised, updated = sync(points, rows, owners)
    np.testing.assert_array_equal(updated, owners)
    after = [list(row) for row in revised]
    expected = dict(sync.expected)
    for other in other_edges:
        sides = CurveSync(other).faces
        selected = [r for r,o in zip(after, owners, strict=True) if o+1 == min(sides)]
        chain, *_ = curve_chain(points, selected, TopoDS.Edge_s(grid.edges.FindKey(other)))
        expected[other] = sides, points[chain]
    for f in sync.faces:
        def inner(mesh):
            counts = edge_uses(r for r, o in zip(mesh, owners, strict=True) if o+1 == f)
            return {pair for pair in counts if pair[::-1] in counts}
        assert inner(rows) == inner(after)
        rings = [points[r] for r, o in zip(after, owners, strict=True) if o+1 == f]
        patches = [Polygon(u) for u in grid.C._surface_uv(*grid.faces[f-1][:2], rings)]
        assert all(p.is_valid and p.area > 0 for p in patches)
        assert abs(sum(p.area for p in patches) - union_all(patches).area) < 1e-8
    for old, new, owner in zip(rows, after, owners, strict=True):
        if owner+1 not in sync.faces:
            np.testing.assert_array_equal(original[old], points[new])
    print(f"{np.count_nonzero(np.linalg.norm(original-points,axis=1)>1e-7)} existing points moved; 0 new points")
    export_and_compare(output, prior, round_number, points, after, owners, before, owners, expected,
                       score_faces=score_faces, patch_faces=sorted(sync.faces), error_face=score_faces[0])
    path = output / f"hull4-r{round_number}-ngons.fbx"
    for f in range(1, len(grid.faces)+1):
        old = boundary_incidence(prior, owners, f)
        new = boundary_incidence(path, owners, f)
        if f not in sync.faces:
            assert old == new, f
        else:
            assert {e for e,n in old.items() if n == (1,0)} <= {e for e,n in new.items() if n == (1,0)}
            print(f"Face {f} paired rim segments: {sum(n==(1,0) for n in old.values())}/{len(old)} -> "
                  f"{sum(n==(1,0) for n in new.values())}/{len(new)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("prior", type=Path)
    args = parser.parse_args()
    run(args.prior, args.output)
