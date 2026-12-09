"""Interpolate the spacing implied by the two discrete CAD rail counts."""
import argparse
from pathlib import Path

from _r212_edge_density import experiment
from _r213_discrete_edge_intervals import intersected_intervals


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    experiment(parser.parse_args().output, round_number=214,
               count_intervals=intersected_intervals, interpolate_spacing=True)
