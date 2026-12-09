"""Keep a coarse equal-arc lattice and allocate the remaining rows by CAD normal turn."""
import argparse
from functools import cache
from pathlib import Path

import numpy as np
from shapely.geometry import LineString
from shapely import get_parts
import _r196_trim_grid as grid
from _r201_seams import run


def arc_rows(face):
    domain = grid.trim_domain(face)
    columns = []

    def breaks(surface, limits, axis, base):
        if axis == 0:
            columns.extend((np.asarray(base[:-1]) + base[1:]) / 2)
            return base
        curve, low, high = grid.C._iso(surface, limits, axis, 0.50)
        budget = len(base) - 1
        cuts = list(grid.C._parameters(curve, max(1, budget // 2), low, high))

        @cache
        def normal_turn(lo, hi):
            worst = 0.0
            for u in columns:
                for segment in get_parts(domain.intersection(LineString([(u, lo), (u, hi)]))):
                    if segment.is_empty or segment.geom_type != "LineString":
                        continue
                    v = np.linspace(segment.bounds[1], segment.bounds[3], 5)
                    _, normals = grid.C._surface_points(surface, np.full_like(v, u), v, False)
                    cosine = np.einsum("ij,ij->i", normals[:-1], normals[1:])
                    sine = np.linalg.norm(np.cross(normals[:-1], normals[1:]), axis=1)
                    worst = max(worst, np.arctan2(sine, cosine).sum())
            return worst

        while len(cuts) < len(base):
            i = max(range(len(cuts)-1), key=lambda j: normal_turn(cuts[j], cuts[j+1]))
            mid = grid.C._parameters(curve, 2, cuts[i], cuts[i+1])[1]
            cuts.insert(i+1, mid)
        print(face, "coarse intervals", budget//2, "final V cuts", cuts)
        return cuts

    _, cells = grid.candidate(face, breaks, domain=domain)
    return cells


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    run(parser.parse_args().output, round_number=205, cell_builder=arc_rows)
