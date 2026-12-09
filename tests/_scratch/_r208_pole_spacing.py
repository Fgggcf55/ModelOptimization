"""Account for loss of transverse CAD spacing when ranking splits near a collapsed side."""
import argparse
from functools import cache, partial
from pathlib import Path

import numpy as np

from _r201_seams import run
from _r206_local_turn import local_turn


def pole_weights(surface, bounds, *, use_opposite_edge=False):
    limits = (bounds[:2], bounds[2:])

    @cache
    def width(axis, station):
        # Use a polyline to distinguish a collapsed side from a closed curve
        # whose endpoints coincide. Apply identical samples at every station.
        transverse = np.linspace(*limits[1 - axis], 9)
        sites = ((station, t) if axis == 0 else (t, station) for t in transverse)
        xyz = np.array([surface.Value(*uv).Coord() for uv in sites])
        return np.linalg.norm(np.diff(xyz, axis=0), axis=1).sum()

    mid_width = [width(axis, np.mean(limits[axis])) for axis in (0, 1)]
    poles = []
    for axis, (lo, hi) in enumerate(limits):
        for end in (lo, hi):
            if mid_width[axis] > 0 and width(axis, end) <= mid_width[axis] * 1e-10:
                poles.append((axis, end))

    def weights(cell):
        result = np.ones(2)
        for axis, end in poles:
            lo, hi = limits[axis]
            low, high = cell.bounds[axis], cell.bounds[axis+2]
            station = (low + high) / 2
            if use_opposite_edge:
                # The physical pole cell terminates in one point. Its only
                # finite transverse side lies opposite that point.
                pole_bound, opposite = (low, high) if end == lo else (high, low)
                if abs(pole_bound - end) <= (hi - lo) * 1e-10:
                    station = opposite
            if (station - (lo + hi) / 2) * (end - (lo + hi) / 2) <= 0:
                continue
            local = width(axis, station)
            if 0 < local < mid_width[axis]:
                # Convert the transverse length ratio to an isotropic linear
                # scale via the geometric mean, retaining the along-axis scale.
                result[axis] = np.sqrt(mid_width[axis] / local)
        return result

    return weights


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    run(parser.parse_args().output, round_number=208,
        cell_builder=partial(local_turn, center_budget=True, direction_weights=pole_weights))
