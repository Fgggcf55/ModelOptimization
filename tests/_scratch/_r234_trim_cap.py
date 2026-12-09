"""Restore a folded face-5 end patch using its two actual native trim corners."""
import argparse
from pathlib import Path

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.TopoDS import TopoDS
from shapely.geometry import Point, Polygon
from shapely import union_all

import _r196_trim_grid as grid
from _r201_seams import verify
from _r220_boundary_strips import boundary, boundary_incidence, edge_uses
from _r221_sync_curve import CurveSync, curve_chain
from _r225_normal_stations import check_patches
from _r230_root_strips import export_and_compare, load_prior


def trim_domain(surface, bounds, loop):
    samples = []
    for key, reverse in loop:
        curve = BRepAdaptor_Curve(TopoDS.Edge_s(grid.edges.FindKey(key)))
        ts = np.linspace(curve.FirstParameter(), curve.LastParameter(), 257)
        for t in (ts[::-1] if reverse else ts)[:-1]:
            samples.append(curve.Value(t).Coord())
    uv, = grid.C._surface_uv(surface, bounds, [samples])
    shape = Polygon(uv)
    assert shape.is_valid
    return shape


def run(prior, output):
    points, rows, owners = load_prior(prior)
    target = np.flatnonzero(owners == 4)
    surface, bounds, _, loops, _ = grid.faces[4]
    uses = edge_uses(rows[i] for i in target)
    bad, = {tuple(sorted((a,b))) for a,b in uses if uses[a,b] + uses[b,a] > 2}
    assert uses[bad] + uses[bad[::-1]] == 3
    rail_key = 16
    rail = TopoDS.Edge_s(grid.edges.FindKey(rail_key))
    chain, *_ = curve_chain(points, [r for r,o in zip(rows, owners, strict=True) if o == 6], rail)
    missing, = [(a,b) for a,b in zip(chain, chain[1:]) if uses[a,b] + uses[b,a] == 0]
    corner, = set(missing) & {chain[0], chain[-1]}
    interior, = set(missing) - {corner}
    cap_key, opposite = None, None
    for key, _ in loops[0]:
        if key == rail_key:
            continue
        curve = BRepAdaptor_Curve(TopoDS.Edge_s(grid.edges.FindKey(key)))
        ends = np.asarray([curve.Value(t).Coord() for t in (curve.FirstParameter(), curve.LastParameter())])
        for end in (0, 1):
            if np.linalg.norm(ends[end] - points[corner]) < .001:
                assert cap_key is None
                cap_key = key
                opposite, = np.flatnonzero(np.linalg.norm(points - ends[1-end], axis=1) < .001)
    assert opposite in bad
    hub, = set(bad) - {opposite}
    patch = [i for i in target if hub in rows[i] and (opposite in rows[i] or corner in rows[i])]
    native = {hub, interior, corner, opposite}
    isolated = set.union(*(set(rows[i]) for i in patch)) - native
    assert isolated and all(not isolated.intersection(row) for i,row in enumerate(rows) if i not in patch)
    domain = trim_domain(surface, bounds, loops[0])
    uv, = grid.C._surface_uv(surface, bounds, [points[sorted(isolated)]])
    assert all(not domain.covers(Point(p)) for p in uv)
    cells = [[hub, interior, corner], [hub, corner, opposite]]
    old_uv = grid.C._surface_uv(surface, bounds, [points[rows[i]] for i in patch])
    new_uv = grid.C._surface_uv(surface, bounds, [points[row] for row in cells])
    for name, parts in (("before",old_uv), ("after",new_uv)):
        patches = [Polygon(coords) for coords in parts]
        footprint = union_all(patches)
        print(f"Local UV {name}: overlap {sum(p.area for p in patches) - footprint.area:.9f}, "
              f"area outside dense CAD trim {footprint.difference(domain).area:.9f}")

    retained = [i for i in range(len(rows)) if i not in patch]
    at = sum(i < patch[0] for i in retained)
    after = [rows[i] for i in retained]
    after[at:at] = cells
    updated = np.insert(owners[retained], at, [4] * len(cells))
    assert boundary(r for r,o in zip(after, updated, strict=True) if o == 4) is not None
    expected = {rail_key:(CurveSync(rail_key).faces, points[chain]),
                cap_key:(CurveSync(cap_key).faces, points[[corner,opposite]])}
    verify(after, points, updated, expected)
    print(f"Face 5: {len(patch)} -> {len(cells)} triangles in native corner patch; "
          f"{len(isolated)} unused off-trim controls; no new or moved points")
    before = [points[row] for row in rows]
    check_patches(before, owners, (5,))
    export_and_compare(output, prior, 234, points, after, updated, before, owners, expected,
                       score_faces=(5, 7, 4, 1, 10), patch_faces=(5, 7), error_face=5)
    path = output / "hull4-r234-ngons.fbx"
    for f in (1,10,24,25):
        assert boundary_incidence(prior,owners,f) == boundary_incidence(path,updated,f)
    for f in (4,5,7):
        for file, own in ((prior,owners),(path,updated)):
            pairs = boundary_incidence(file,own,f)
            if pairs is not None:
                print(file.stem, f, len(pairs), "boundary segments,",
                      sum(count == (1,0) for count in pairs.values()), "oppositely paired")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("prior", type=Path)
    args = parser.parse_args()
    run(args.prior, args.output)
