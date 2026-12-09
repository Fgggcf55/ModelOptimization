"""Rank a pole cell by the number of CAD rail segments it actually intersects."""
import argparse
from pathlib import Path

import numpy as np

from _r212_edge_density import experiment


def intersected_intervals(samples, low, high):
    # An interior rail vertex separates two segments. A vertex coinciding
    # with either cut is already represented by that end of the interval.
    tolerance = 1e-8 * (samples[-1] - samples[0])
    return 1 + np.count_nonzero((samples > low + tolerance) & (samples < high - tolerance))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    experiment(parser.parse_args().output, round_number=213, count_intervals=intersected_intervals)
