"""Remove one interior cut where the CAD surface turns least over the combined span."""
import argparse
from pathlib import Path

import numpy as np
from OCP.gp import gp_Pnt, gp_Vec
from shapely.geometry import Point, Polygon

from fbx_tools import FBX

import _r196_trim_grid as grid
from _r200_hull4_compare import read_back
from _r220_strip_score import sample_distances, tessellation
from _r220_boundary_strips import boundary, edge_uses, rebuild
from _r221_sync_curve import run
from _r223_moi_deviation import compare_reference, moi_mesh
from _r223_quad_diagonal import order_quad
from _r224_rail_stations import align_rail
from _r225_normal_stations import check_patches


def max_turn(surface, bounds, start, end):
    angles = []
    for fraction in (.1, .5, .9):
        v = bounds[2] + fraction * (bounds[3] - bounds[2])
        normals = []
        for u in np.linspace(start, end, 9):
            p, du, dv = gp_Pnt(), gp_Vec(), gp_Vec()
            surface.D1(u, v, p, du, dv)
            normals.append(du.Crossed(dv).Normalized().Coord())
        normals = np.asarray(normals)
        dots = np.sum(normals[:-1] * normals[1:], axis=1)
        angles.append(np.degrees(np.arccos(np.clip(dots, -1, 1))).sum())
    return max(angles)


def merge_pair(face, rows, points):
    surface, bounds, *_ = grid.faces[face - 1]
    ids = np.unique(np.concatenate(rows))
    projected, = grid.C._surface_uv(surface, bounds, [points[ids]])
    uv = dict(zip(ids, np.asarray(projected), strict=True))
    edges = [edge_uses([row]) for row in rows]
    candidates = []
    for i, first in enumerate(rows):
        for j in range(i + 1, len(rows)):
            shared = [(a,b) for a,b in edges[i] if (b,a) in edges[j]]
            if not shared:
                continue
            (a,b), = shared
            second = rows[j]
            assert abs(uv[a][0] - uv[b][0]) < 1e-7
            stations = [uv[k][0] for k in np.r_[first, second]]
            turn = max_turn(surface, bounds, min(stations), max(stations))
            candidates.append((turn, i, j, a, b))
    assert len(candidates) == len(rows) - 1
    cost, i, j, a, b = min(candidates)
    outline = boundary([rows[i], rows[j]])
    following = dict(outline)
    merged = [int(rows[i][0])]
    for _ in range(len(outline) - 1):
        merged.append(following[merged[-1]])
    assert following[merged[-1]] == merged[0] and len(set(merged)) == len(outline)
    footprint = Polygon([uv[k] for k in merged])
    prior = [Polygon([uv[k] for k in rows[n]]) for n in (i, j)]
    assert footprint.is_valid and footprint.symmetric_difference(prior[0].union(prior[1])).area < 1e-10
    output = [np.asarray(merged) if n == i else row for n, row in enumerate(rows) if n != j]
    assert boundary(output) == boundary(rows)
    removed = edge_uses(rows) - edge_uses(output)
    assert removed == {(a,b):1, (b,a):1} and not edge_uses(output) - edge_uses(rows)
    print(f"Face {face} cut U {uv[a][0]:.6f}, turn {cost:.4f} degrees out of {len(candidates)} pairs, "
          f"arities {len(rows[i])} + {len(rows[j])} -> {len(merged)}")
    return output


def compare_merge_patch(prior, candidate, face, *, prior_count=2, resolution=21):
    paths = (prior, candidate)
    rows = [FBX(path).polygons()[0] for path in paths]
    common = set(map(tuple, rows[0])) & set(map(tuple, rows[1]))
    changed = [[i for i, row in enumerate(group) if tuple(row) not in common] for group in rows]
    assert list(map(len, changed)) == [prior_count, 1]
    meshes = [read_back(path) for path in paths]
    surface, bounds, *_ = grid.faces[face - 1]
    ring = meshes[1][changed[1][0]]
    uv, = grid.C._surface_uv(surface, bounds, [ring])
    footprint = Polygon(uv)
    assert footprint.is_valid
    u0, v0, u1, v1 = footprint.bounds
    ticks = (np.arange(resolution) + .5) / resolution
    probes = [surface.Value(u, v).Coord() for u in u0 + ticks * (u1 - u0)
              for v in v0 + ticks * (v1 - v0) if footprint.covers(Point(u, v))]
    ref_triangles, ref_faces = moi_mesh()
    distances = sample_distances(ref_triangles[ref_faces + 1 == face], probes)
    print(f"MoI OBJ on merge patch {len(probes)} probes "
          f"P95/max {np.percentile(distances,95):.4f}/{max(distances):.4f} mm")
    for path, rings, indices in zip(paths, meshes, changed, strict=True):
        triangles, owners = tessellation(path, rings)
        distances = sample_distances(triangles[np.isin(owners, indices)], probes)
        a, b, c = triangles.transpose(1, 0, 2)
        area = np.linalg.norm(np.cross(b - a, c - a), axis=1).sum() / 2e6
        print(f"{path.stem}: whole Blender mesh {len(triangles)} triangles, area {area:.5f} m2, "
              f"merge patch U [{u0:.6f}, {u1:.6f}] {len(probes)} probes "
              f"P95/max {np.percentile(distances,95):.4f}/{max(distances):.4f} mm")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("prior", type=Path)
    args = parser.parse_args()
    actual, owners = run(args.output, args.prior, round_number=226, rebuild_face=(10, rebuild),
                         order_quad=order_quad, baseline_positions=align_rail, merge_strips=merge_pair,
                         score_faces=(10, 2, 4, 1, 5, 7))
    candidate = args.output / "hull4-r226-ngons.fbx"
    check_patches(actual, owners, (10, 2, 4))
    compare_reference(10, candidate, actual, owners, args.output / "hull4-r226-error.png")
    compare_merge_patch(args.prior, candidate, 10)
