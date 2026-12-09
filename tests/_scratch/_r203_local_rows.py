"""Retain chord-error splits only in the U columns that need them."""
import argparse
from functools import cache
from pathlib import Path

import numpy as np
from shapely import get_parts, union_all
from shapely.geometry import Polygon

import _r196_trim_grid as grid
from _r201_seams import run
from _r202_chord_rows import chord_error


def local_rows(face):
    domain = grid.trim_domain(face)
    surf, bounds, *_ = grid.faces[face - 1]
    curve, a, b = grid.C._iso(surf, bounds, 0, 0.5)
    n = grid.C._axis_count(surf, bounds, 0, grid.policy, 232492)
    u_cuts = np.asarray(grid.C._parameters(curve, n, a, b))
    columns = (u_cuts[:-1] + u_cuts[1:]) / 2
    budget = grid.C._axis_count(surf, bounds, 1, grid.policy, 232492)

    @cache
    def errors(lo, hi):
        return [chord_error(surf, domain, [u], lo, hi) for u in columns]

    leaves = [(bounds[2], bounds[3])]
    split = {}
    while len(leaves) < budget:
        index = max(range(len(leaves)), key=lambda i: max(errors(*leaves[i])))
        lo, hi = leaves[index]
        mid = split[lo, hi] = (lo + hi) / 2
        leaves[index:index+1] = [(lo, mid), (mid, hi)]
    tolerance = max(max(errors(*interval)) for interval in leaves)

    def endpoints(i, lo, hi):
        if (lo, hi) in split and errors(lo, hi)[i] > tolerance:
            mid = split[lo, hi]
            return endpoints(i, lo, mid) + endpoints(i, mid, hi)
        return [hi]

    rows = [[bounds[2], *endpoints(i, *bounds[2:])] for i in range(n)]
    cells = []
    for i, (u0, u1) in enumerate(zip(u_cuts, u_cuts[1:])):
        for lo, hi in zip(rows[i], rows[i][1:]):
            left = rows[i-1] if i else []
            right = rows[i+1] if i+1 < n else []
            outline = [(u0, lo), (u1, lo), *((u1, v) for v in right if lo < v < hi),
                       (u1, hi), (u0, hi), *((u0, v) for v in reversed(left) if lo < v < hi)]
            for piece in get_parts(domain.intersection(Polygon(outline))):
                if piece.area > domain.area * 1e-12:
                    assert piece.geom_type == "Polygon" and not piece.interiors
                    cells.append(piece)
    merged = union_all(cells)
    assert merged.symmetric_difference(domain).area < 1e-10 * domain.area
    assert abs(sum(cell.area for cell in cells) - domain.area) < 1e-10 * domain.area
    print(face, "per-column V intervals", [len(row)-1 for row in rows],
          "chord threshold mm", tolerance, "polygons", len(cells))
    return cells


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    run(parser.parse_args().output, round_number=203, cell_builder=local_rows)
