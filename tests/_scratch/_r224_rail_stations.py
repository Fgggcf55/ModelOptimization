"""Align the dense, shared CAD rail with the opposite endpoints of existing strip cuts."""
import argparse
from pathlib import Path

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.TopoDS import TopoDS

import _r196_trim_grid as grid
from _hull4_whole_wire import whole_wire
from _r200_hull4_compare import read_back
from _r220_boundary_strips import edge_uses, rebuild
from _r221_sync_curve import curve_chain, run
from _r223_moi_deviation import compare_reference
from _r223_quad_diagonal import order_quad


def align_rail(points, rows, owners, sync):
    face = 10
    surface, bounds, *_ = grid.faces[face - 1]
    group = [row for row, owner in zip(rows, owners, strict=True) if owner + 1 == face]
    edge = TopoDS.Edge_s(grid.edges.FindKey(sync.key))
    chain, parameters, _, _ = curve_chain(points, group, edge)
    rail = set(chain)
    uses = edge_uses(group)
    cuts = [(a, b) for a, b in uses if a in rail and b not in rail and (b, a) in uses]
    assert cuts and len({a for a, _ in cuts}) == len(cuts)
    curve = BRepAdaptor_Curve(edge)
    start, end = curve.FirstParameter(), curve.LastParameter()

    def uv(xyz):
        values, = grid.C._surface_uv(surface, bounds, [np.asarray(xyz)])
        return np.asarray(values)

    rail_uv = uv(points[chain])
    axis = np.argmax(np.ptp(rail_uv, axis=0))
    increasing = rail_uv[-1, axis] > rail_uv[0, axis]
    original = points.copy()
    updates = {}
    errors = []
    for a, b in cuts:
        i = chain.index(a)
        assert 0 < i < len(chain) - 1
        target = uv([points[b]])[0, axis]
        lo, hi = (start + parameters[j] * (end - start) for j in chain[i-1:i+2:2])
        assert min(rail_uv[i-1,axis], rail_uv[i+1,axis]) < target < max(rail_uv[i-1,axis], rail_uv[i+1,axis])
        for _ in range(32):
            mid = (lo + hi) / 2
            xyz = curve.Value(mid).Coord()
            station = uv([xyz])[0, axis]
            if (station < target) == increasing:
                lo = mid
            else:
                hi = mid
        assert abs(station - target) < 1e-7
        updates[a] = xyz
        errors.append(abs(rail_uv[i,axis] - target))

    for a, xyz in updates.items():
        points[a] = xyz
    stations = uv(points[chain])[:,axis]
    assert np.all(np.diff(stations) * (1 if increasing else -1) > 0)
    impacted = {o + 1 for r, o in zip(rows, owners, strict=True) if updates.keys() & set(r)}
    assert impacted == sync.faces
    np.testing.assert_allclose(original[chain], sync.expected[sync.key][1], atol=1e-7, rtol=0)
    sync.expected[sync.key] = (sync.faces, points[chain].copy())
    moved = list(updates)
    print(f"CAD rail {sync.key}, {len(moved)} existing vertices repositioned, faces {sorted(impacted)}, "
          f"maximum native station difference {max(errors):.6f} -> <1e-7, "
          f"largest move {np.linalg.norm(points[moved]-original[moved], axis=1).max():.4f} mm")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("prior", type=Path)
    args = parser.parse_args()
    actual, owners = run(args.output, args.prior, round_number=224, rebuild_face=(10, rebuild),
                         order_quad=order_quad, reposition=align_rail)
    compare_reference(10, args.output / "hull4-r224-ngons.fbx", actual, owners, args.output / "hull4-r224-error.png")
    for path, mesh in ((args.prior, read_back(args.prior)), (args.output / "hull4-r224-ngons.fbx", actual)):
        print(path.stem)
        whole_wire(mesh, owners)
