"""Dissolve a terminal pole-corner split finer than the coarser CAD rail."""
import argparse
from functools import partial
from pathlib import Path

import numpy as np

from _r208_pole_spacing import pole_weights
from _r212_edge_density import experiment
from _r213_discrete_edge_intervals import intersected_intervals


def sparse_rail_rule(trim, columns):
    limits = trim.bounds[:2], trim.bounds[2:]
    corners = []
    for axis, start, stop, rails in columns:
        counts = [np.diff(np.interp([start, stop], samples, ids))[0] for samples, ids in rails]
        if np.isclose(*counts):
            continue
        sparse = int(np.argmin(counts))
        pole = start if np.isclose(start, limits[axis][0]) else stop
        corners.append((axis, pole, limits[1-axis][sparse], rails[sparse]))

    def redundant(cell, split_axis, mid):
        bounds = cell.bounds
        for axis, pole, side, (samples, ids) in corners:
            cross = 1 - axis
            if axis != split_axis:
                continue
            low, high = bounds[axis], bounds[axis + 2]
            if not (low < mid < high and min(abs(low - pole), abs(high - pole)) < 1e-8):
                continue
            if min(abs(bounds[cross] - side), abs(bounds[cross + 2] - side)) >= 1e-8:
                continue
            # Each child would occupy less than one native sample interval.
            # Keep dividers that already land on a CAD sample.
            left, cut, right = np.interp([low, mid, high], samples, ids)
            if max(cut - left, right - cut) < 1 - 1e-8 and abs(cut - round(cut)) > 1e-8:
                return True
        return False

    return redundant


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    experiment(parser.parse_args().output, round_number=217,
               count_intervals=intersected_intervals, interpolate_spacing=True,
               base_weights=partial(pole_weights, use_opposite_edge=True), merge_rule=sparse_rail_rule)
