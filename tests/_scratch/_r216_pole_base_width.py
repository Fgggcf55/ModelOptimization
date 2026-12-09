"""Use the finite transverse side of pole-incident cells in the R214 ranking."""
import argparse
from functools import partial
from pathlib import Path

from _r208_pole_spacing import pole_weights
from _r212_edge_density import experiment
from _r213_discrete_edge_intervals import intersected_intervals


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    experiment(parser.parse_args().output, round_number=216,
               count_intervals=intersected_intervals, interpolate_spacing=True,
               base_weights=partial(pole_weights, use_opposite_edge=True))
