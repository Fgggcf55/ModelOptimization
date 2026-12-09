"""Redistribute the face 8 strip stations by CAD normal turn on its fixed FBX rim."""
import argparse
from pathlib import Path

import numpy as np
from OCP.TopoDS import TopoDS
from shapely import union_all
from shapely.geometry import Polygon

import _r196_trim_grid as grid
from _r220_boundary_strips import boundary, boundary_incidence
from _r221_sync_curve import CurveSync, curve_chain
from _r230_root_strips import export_and_compare, load_prior, root_stations
from _r231_insert_stations import split_outer_loop


def cut_stations(points, source, surface, bounds, stations):
    ends = boundary(source)
    ids = sorted({v for pair in ends for v in pair})
    uv, = grid.C._surface_uv(surface, bounds, [points[ids]])
    u = {v: coord[0] for v, coord in zip(ids, uv, strict=True)}
    xyz = list(points)
    additions = {}
    chords = []
    for station in stations:
        hits = {v for v in ids if abs(u[v] - station) <= 1e-8}
        for a, b in sorted(ends):
            if a in hits or b in hits or not min(u[a], u[b]) < station < max(u[a], u[b]):
                continue
            lo, hi = 0., 1.
            for _ in range(32):
                mid = (lo + hi) / 2
                point = points[a] + mid * (points[b] - points[a])
                coords, = grid.C._surface_uv(surface, bounds, [[point]])
                value = coords[0][0]
                if (value < station) == (u[a] < u[b]):
                    lo = mid
                else:
                    hi = mid
            assert abs(value - station) < 1e-7
            vertex = len(xyz)
            xyz.append(point)
            additions.setdefault((a, b), []).append((mid, vertex))
            hits.add(vertex)
        assert len(hits) == 2, (station, hits)
        chords.append(sorted(hits))
    inserts = {}
    for (a, b), parts in additions.items():
        ordered = [v for _, v in sorted(parts)]
        inserts[a, b] = ordered
        inserts[b, a] = ordered[::-1]
    return np.asarray(xyz), inserts, chords


def run(prior, output):
    points, rows, owners = load_prior(prior)
    face = 8
    selected = np.flatnonzero(owners == face-1)
    source = [rows[i] for i in selected]
    surface, bounds, *_ = grid.faces[face-1]
    stations = root_stations(surface, bounds, *bounds[:2], len(source))[1:-1]
    xyz, inserts, chords = cut_stations(points, source, surface, bounds, stations)
    expanded = [[v for a,b in zip(row, np.roll(row,-1)) for v in (a, *inserts.get((a,b), ()))] for row in rows]
    cells = split_outer_loop([expanded[i] for i in selected], chords)
    assert len(cells) == len(source)
    patches = [Polygon(u) for u in grid.C._surface_uv(surface, bounds, [xyz[r] for r in cells])]
    assert all(p.is_valid and p.area > 0 for p in patches)
    assert abs(union_all(patches).area - sum(p.area for p in patches)) < 1e-8
    replacement = iter(cells)
    after = [next(replacement) if owner == face-1 else row for row, owner in zip(expanded, owners, strict=True)]
    assert next(replacement, None) is None
    print("Face 8 CAD stations", stations.round(6))
    print(f"{len(source)} strips; {len(xyz)-len(points)} new points on existing FBX rim segments")
    edge = TopoDS.Edge_s(grid.edges.FindKey(10))
    chain, *_ = curve_chain(points, source, edge)
    expected = {10: (CurveSync(10).faces, points[chain])}
    export_and_compare(output, prior, 249, xyz, after, owners, [points[r] for r in rows], owners, expected,
                       score_faces=(8, 1, 5, 7, 10), patch_faces=(8,), error_face=8)
    path = output / "hull4-r249-ngons.fbx"
    for f in range(1, len(grid.faces) + 1):
        old = boundary_incidence(prior, owners, f)
        new = boundary_incidence(path, owners, f)
        if old is None:
            assert new is None
            continue
        wanted = {}
        for (a, b), counts in old.items():
            chain = [a, *inserts.get((a,b), ()), b]
            wanted.update(dict.fromkeys(zip(chain, chain[1:]), counts))
        assert new == wanted, f
        if f == face:
            print(f"Face 8 rim: {sum(n == (1,0) for n in new.values())}/{len(new)} oppositely paired")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("prior", type=Path)
    args = parser.parse_args()
    run(args.prior, args.output)
