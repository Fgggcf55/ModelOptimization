"""Redistribute a fixed number of aligned strip cuts by accumulated CAD normal turn."""
import argparse
from pathlib import Path

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.TopoDS import TopoDS
from OCP.gp import gp_Pnt, gp_Vec
from shapely import make_valid, union_all
from shapely.geometry import Polygon

import _r196_trim_grid as grid
from _hull4_whole_wire import whole_wire
from _r200_hull4_compare import read_back
from _r220_boundary_strips import rebuild
from _r221_sync_curve import CurveSync, curve_chain, run
from _r223_moi_deviation import compare_reference
from _r223_quad_diagonal import order_quad
from _r224_rail_stations import align_rail


def normal_stations(surface, bounds, lo, hi, count):
    """Give each strip equal integrated normal turn, measured across three V tracks."""
    stations = np.linspace(lo, hi, 257)
    increments = []
    for fraction in (.1, .5, .9):
        v = bounds[2] + fraction * (bounds[3] - bounds[2])
        normals = []
        for u in stations:
            p, du, dv = gp_Pnt(), gp_Vec(), gp_Vec()
            surface.D1(u, v, p, du, dv)
            normal = du.Crossed(dv).Normalized()
            normals.append(normal.Coord())
        normals = np.asarray(normals)
        cosine = np.sum(normals[:-1] * normals[1:], axis=1)
        increments.append(np.arccos(np.clip(cosine, -1, 1)))
    cumulative = np.r_[0, np.cumsum(np.mean(increments, axis=0))]
    assert np.all(np.diff(cumulative) > 0)
    return np.interp(np.linspace(0, cumulative[-1], count + 1), cumulative, stations)


def redistribute(points, rows, owners, sync, *, build_stations=normal_stations):
    surface, bounds, *_ = grid.faces[9]
    group = [r for r, o in zip(rows, owners, strict=True) if o == 9]

    def coordinates(xyz):
        uv, = grid.C._surface_uv(surface, bounds, [xyz])
        return np.asarray(uv)[:, 0]

    old = points.copy()
    rails = {}
    for key in (11, sync.key):
        edge = TopoDS.Edge_s(grid.edges.FindKey(key))
        chain, _, _, _ = curve_chain(points, group, edge)
        curve = BRepAdaptor_Curve(edge)
        before = coordinates(points[chain])
        forward = before[-1] > before[0]
        if not forward:
            chain, before = chain[::-1], before[::-1]
        assert np.all(np.diff(before) > 0)
        if key == 11:
            from _r220_boundary_strips import edge_uses
            uses = edge_uses(group)
            rail = set(chain)
            anchors = {a for a, b in uses if a in rail and b not in rail and (b, a) in uses}
            source = np.array([u for i, u in zip(chain, before, strict=True)
                               if i in anchors or i in (chain[0], chain[-1])])
            target = build_stations(surface, bounds, source[0], source[-1], len(group))
            assert len(source) == len(target)
        else:
            # The caps of a trimmed face need not be exact iso-lines. The
            # interior strip endpoints match, and both original caps stay fixed.
            for station in source[1:-1]:
                assert min(abs(before - station)) < 1e-7
        desired = np.interp(before, source, target)
        desired[[0, -1]] = before[[0, -1]]
        for i, station in zip(chain[1:-1], desired[1:-1], strict=True):
            lo, hi = curve.FirstParameter(), curve.LastParameter()
            for _ in range(36):
                mid = (lo + hi) / 2
                xyz = curve.Value(mid).Coord()
                u, = coordinates([xyz])
                if (u < station) == forward:
                    lo = mid
                else:
                    hi = mid
            points[i] = xyz
        final = coordinates(points[chain])
        np.testing.assert_allclose(final, desired, atol=1e-7, rtol=0)
        assert np.all(np.diff(final) > 0)
        rails[key] = final
        sync.expected[key] = (CurveSync(key).faces, points[chain].copy())
        print(f"Rail {key}, {len(chain)-2} interior controls, adjacent faces {sorted(sync.expected[key][0])}")
    for station in rails[11][1:-1]:
        assert min(abs(rails[sync.key] - station)) < 1e-7
    moved = np.flatnonzero(np.linalg.norm(points - old, axis=1) > 1e-6)
    print("Stations from CAD", target.round(5))
    print(f"{len(moved)} moved existing controls, max movement "
          f"{np.linalg.norm(points[moved]-old[moved], axis=1).max():.3f} mm")
    affected = {int(o)+1 for row, o in zip(rows, owners, strict=True) if np.isin(row, moved).any()}
    assert affected == set.union(*(entry[0] for entry in sync.expected.values()))
    print("Affected faces", sorted(affected))


def check_patches(mesh, owners, faces):
    for face in faces:
        surface, bounds, *_ = grid.faces[face - 1]
        surface = grid.parametric_surface(face)
        rings = [r for r, o in zip(mesh, owners, strict=True) if o + 1 == face]
        patches = [Polygon(uv) for uv in grid.C._surface_uv(surface, bounds, rings)]
        invalid = sum(not patch.is_valid for patch in patches)
        valid = [patch if patch.is_valid else make_valid(patch) for patch in patches]
        footprint = union_all(valid).area
        overlap = (sum(patch.area for patch in valid) - footprint) / footprint
        print(f"Face {face} invalid UV polygons {invalid}, overlap fraction {overlap:.7f}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("prior", type=Path)
    args = parser.parse_args()
    actual, owners = run(args.output, args.prior, round_number=225, rebuild_face=(10, rebuild),
                         order_quad=order_quad, baseline_positions=align_rail, reposition=redistribute,
                         score_faces=(10, 2, 4, 1, 5, 7))
    candidate = args.output / "hull4-r225-ngons.fbx"
    compare_reference(10, candidate, actual, owners, args.output / "hull4-r225-error.png")
    for path, mesh in ((args.prior, read_back(args.prior)), (candidate, actual)):
        print(path.stem)
        check_patches(mesh, owners, (10, 2, 4))
        whole_wire(mesh, owners)
