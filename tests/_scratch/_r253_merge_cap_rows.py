"""Dissolve the middle V rail between the two rows of an end patch."""
import argparse
from pathlib import Path

import numpy as np
from shapely.geometry import Polygon

import _r196_trim_grid as grid
from _r220_boundary_strips import boundary, boundary_incidence, edge_uses
from _r230_root_strips import export_and_compare, load_prior


def join_rows(points, group, face):
    surface, bounds, *_ = grid.faces[face-1]
    ids = np.unique(np.concatenate(group))
    coords, = grid.C._surface_uv(surface, bounds, [points[ids]])
    uv = dict(zip(ids, np.asarray(coords), strict=True))
    middle = (bounds[2] + bounds[3]) / 2
    # At a collapsed CAD end any V maps to the same point. Identify it by
    # its U and its unique mesh control, independently of its projected V.
    middle_ids = {v for v in ids if abs(uv[v][1] - middle) < 1e-6}
    for end in bounds[:2]:
        corners = [v for v in ids if abs(uv[v][0] - end) < 1e-6]
        if len(corners) == 1:
            middle_ids.update(corners)
    partner = {}
    for i, row in enumerate(group):
        shared, = [(a,b) for a,b in edge_uses([row]) if a in middle_ids and b in middle_ids]
        assert shared not in partner
        partner[shared] = i
    assert all(pair[::-1] in partner for pair in partner)
    cells = []
    for (a,b), i in partner.items():
        j = partner[b,a]
        if j < i:
            continue
        outlines = boundary([group[i],group[j]])
        links = dict(outlines)
        cell = [group[i][0]]
        for _ in range(len(outlines)-1):
            cell.append(links[cell[-1]])
        assert links[cell[-1]] == cell[0] and len(set(cell)) == len(cell)
        polygons = [Polygon([uv[v] for v in row]) for row in (group[i],group[j],cell)]
        assert all(p.is_valid and p.area > 0 for p in polygons)
        assert polygons[0].union(polygons[1]).symmetric_difference(polygons[2]).area < 1e-8
        cells.append(cell)
    assert len(cells)*2 == len(group) and boundary(cells) == boundary(group)
    removed = edge_uses(group) - edge_uses(cells)
    assert set(removed) == set(partner) and not edge_uses(cells) - edge_uses(group)
    return cells


def run(prior, output, *, face=26, round_number=253):
    points, rows, owners = load_prior(prior)
    indices = np.flatnonzero(owners == face-1)
    source = [rows[i] for i in indices]
    cells = join_rows(points, source, face)
    at = indices[0]
    after = [row for row,o in zip(rows, owners, strict=True) if o+1 != face]
    after[at:at] = cells
    updated = np.insert(owners[owners != face-1], at, [face-1] * len(cells))
    print(f"Face {face}: {len(source)} -> {len(cells)} editable polygons; zero new or moved vertices")
    export_and_compare(output, prior, round_number, points, after, updated, [points[r] for r in rows],
                       owners, {}, score_faces=(face, 28 if face==26 else 26, 24, 25),
                       patch_faces=(face,), error_face=face)
    path = output / f"hull4-r{round_number}-ngons.fbx"
    for f in range(1, len(grid.faces)+1):
        assert boundary_incidence(prior, owners, f) == boundary_incidence(path, updated, f), f
    print("Verified unchanged boundary incidence on all 31 CAD faces")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("prior", type=Path)
    args = parser.parse_args()
    run(args.prior, args.output)
