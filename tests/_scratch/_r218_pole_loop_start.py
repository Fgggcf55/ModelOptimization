"""Start each merged corner polygon at the physical CAD pole before FBX export."""
import argparse
from functools import partial
from pathlib import Path

import numpy as np
from shapely.geometry import Polygon
from shapely.geometry.polygon import orient

from _r208_pole_spacing import pole_weights
from _r212_edge_density import experiment
from _r213_discrete_edge_intervals import intersected_intervals
from _r217_sparse_rail import sparse_rail_rule


def start_at_pole(cell, trim, reverse):
    ring = np.asarray(orient(cell, sign=-1 if reverse else 1).exterior.coords)[:-1]
    xyz = np.asarray([trim.surface.Value(u, v).Coord() for u, v in ring])
    for pole in trim.poles:
        at_pole = np.linalg.norm(xyz - pole, axis=1) < 1e-6
        if at_pole.any():
            # Several UV corners can weld to the same physical pole. Start at
            # the first in winding order so that the weld retains corner zero.
            first, = np.flatnonzero(at_pole & ~np.roll(at_pole, 1))
            return Polygon(np.roll(ring, -first, axis=0), cell.interiors)
    raise ValueError("Merged pole cell has no corner at its CAD pole")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    experiment(parser.parse_args().output, round_number=218,
               count_intervals=intersected_intervals, interpolate_spacing=True,
               base_weights=partial(pole_weights, use_opposite_edge=True),
               merge_rule=sparse_rail_rule, order_merged=start_at_pole)
