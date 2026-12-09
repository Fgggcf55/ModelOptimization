"""Reuse distinct transverse stations on face 8 while keeping its entire FBX rim."""
import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np
from shapely import union_all
from shapely.geometry import Polygon

import _r196_trim_grid as grid
from _r220_boundary_strips import boundary, boundary_incidence
from _r230_root_strips import export_and_compare, load_prior
from _r231_insert_stations import split_outer_loop


def rim(rows):
    links = defaultdict(list)
    for a, b in boundary(rows):
        links[a].append(b)
        links[b].append(a)
    assert all(len(others) == 2 for others in links.values())
    first = min(links)
    cycle = [first, min(links[first])]
    while len(cycle) < len(links):
        cycle.append(next(v for v in links[cycle[-1]] if v != cycle[-2]))
    assert first in links[cycle[-1]] and len(set(cycle)) == len(links)
    return cycle


def run(prior, output):
    points, rows, owners = load_prior(prior)
    face = 8
    selected = np.flatnonzero(owners == face-1)
    old = [rows[i] for i in selected]
    cycle = rim(old)
    surface, bounds, _, loops, _ = grid.faces[face-1]
    uv = np.asarray(grid.C._surface_uv(surface, bounds, [points[cycle]])[0])
    footprint = Polygon(uv)
    old_shapes = [Polygon(u) for u in grid.C._surface_uv(surface, bounds, [points[row] for row in old])]
    assert footprint.is_valid and all(p.is_valid for p in old_shapes)
    if footprint.exterior.is_ccw != max(old_shapes, key=lambda p: p.area).exterior.is_ccw:
        cycle.reverse()
        uv = uv[::-1]
    # Near-coincident endpoints come from separate trim and paving samples.
    # Cluster in U at one eighth of a frozen CAD cell, then choose the pair
    # closest to an isoparametric chord within each interior cluster.
    width = bounds[1] - bounds[0]
    tolerance = width / (8 * max(grid.counts[key] for key, _ in loops[0]))
    ordered = np.argsort(uv[:, 0], kind="stable")
    clusters = np.split(ordered, np.flatnonzero(np.diff(uv[ordered, 0]) > tolerance) + 1)
    chords = []
    for group in clusters[1:-1]:
        lower = [i for i in group if abs(uv[i, 1] - bounds[2]) < 1e-5]
        upper = [i for i in group if abs(uv[i, 1] - bounds[3]) < 1e-5]
        assert lower and upper and len(lower) + len(upper) == len(group)
        _, a, b = min((abs(uv[i, 0] - uv[j, 0]), cycle[i], cycle[j]) for i in lower for j in upper)
        chords.append((a, b))
    cells = split_outer_loop([cycle], chords)
    patches = [Polygon(u) for u in grid.C._surface_uv(surface, bounds, [points[row] for row in cells])]
    assert all(p.is_valid and p.area > 0 for p in patches)
    union = union_all(patches)
    assert abs(sum(p.area for p in patches) - union.area) < 1e-8
    assert union.symmetric_difference(footprint).area < 1e-8
    print(f"Face 8: {len(old)} -> {len(cells)} cells; {len(chords)} cuts, {len(cycle)} unchanged rim points; "
          f"old footprint vs rim UV area {union_all(old_shapes).symmetric_difference(footprint).area:.9g}")
    after = [row for i, row in enumerate(rows) if owners[i] != face-1]
    at = selected[0]
    after[at:at] = cells
    updated = np.insert(owners[owners != face-1], at, [face-1] * len(cells))
    export_and_compare(output, prior, 248, points, after, updated, [points[r] for r in rows],
                       owners, {}, score_faces=(8, 1, 5, 7, 10), patch_faces=(8,), error_face=8)
    path = output / "hull4-r248-ngons.fbx"
    for f in range(1, len(grid.faces) + 1):
        original = boundary_incidence(prior, owners, f)
        actual = boundary_incidence(path, updated, f)
        if original is None:
            assert actual is None
            continue
        assert {tuple(sorted(e)) for e in original} == {tuple(sorted(e)) for e in actual}
        assert {e for e, n in original.items() if n == (1, 0)} <= {e for e, n in actual.items() if n == (1, 0)}
        if f == face:
            for source in (original, actual):
                print(f"Face 8 rim: {sum(n == (1,0) for n in source.values())}/{len(source)} oppositely paired")
        if f not in {2, 3, 4, 7, 8}:
            assert actual == original


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("prior", type=Path)
    args = parser.parse_args()
    run(args.prior, args.output)
