"""Limit the interior reach of partially covered CAD edge sampling intervals."""
import argparse
from pathlib import Path

import numpy as np

from _r212_edge_density import experiment
from _r213_discrete_edge_intervals import intersected_intervals


def local_span(surface, box, axis, side, discrete, fractional):
    cross = 1 - axis
    near = np.clip(side, box[cross], box[cross + 2])
    if near == side:
        return discrete

    def point(u, v):
        uv = (u, v) if axis == 0 else (v, u)
        return np.asarray(surface.Value(*uv).Coord())

    low, high = box[axis], box[axis + 2]
    middle = (low + high) / 2
    on_edge = point(middle, side)
    distance = np.linalg.norm(point(middle, near) - on_edge)
    edge_length = np.linalg.norm(point(low, side) - on_edge) + np.linalg.norm(point(high, side) - on_edge)
    # Attenuate only the difference caused by counting partially covered
    # segments in full. One local rail pitch is the e-folding distance.
    if fractional <= 0 or edge_length <= 0:
        return discrete
    pitch = edge_length / fractional
    return fractional + (discrete - fractional) * np.exp(-distance / pitch)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    experiment(parser.parse_args().output, round_number=215, count_intervals=intersected_intervals,
               interpolate_spacing=True, adjust_span=local_span)
