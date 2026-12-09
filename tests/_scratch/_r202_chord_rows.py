"""Allocate the V row budget by measured CAD chord error on the trimmed face."""
import argparse
from functools import cache
from pathlib import Path

import numpy as np
from shapely import get_parts
from shapely.geometry import LineString

import _r196_trim_grid as grid
from _r201_seams import run


def chord_rows(face):
    domain = grid.trim_domain(face)
    surf, bounds, *_ = grid.faces[face - 1]
    columns = []

    def breaks(surface, limits, axis, base):
        if axis == 0:
            columns.extend((np.asarray(base[:-1]) + base[1:]) / 2)
            return base

        @cache
        def error(low, high):
            worst = 0.0
            for u in columns:
                segment = LineString([(u, low), (u, high)])
                for part in get_parts(domain.intersection(segment)):
                    if part.geom_type != "LineString" or part.is_empty:
                        continue
                    a, b = part.bounds[1], part.bounds[3]
                    points = np.array([surf.Value(u, v).Coord() for v in np.linspace(a, b, 5)])
                    chord = points[-1] - points[0]
                    offsets = points[1:-1] - points[0]
                    fractions = np.clip(offsets @ chord / max(chord @ chord, 1e-30), 0, 1)
                    distances = np.linalg.norm(offsets - fractions[:, None] * chord, axis=1)
                    worst = max(worst, distances.max())
            return worst

        cuts = [limits[2], limits[3]]
        while len(cuts) < len(base):
            index = max(range(len(cuts) - 1), key=lambda i: error(cuts[i], cuts[i+1]))
            cuts.insert(index+1, (cuts[index] + cuts[index+1]) / 2)
        print("V cuts", cuts, flush=True)
        return cuts

    _, cells = grid.candidate(face, breaks, domain=domain)
    return cells


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    run(parser.parse_args().output, round_number=202, cell_builder=chord_rows)
