"""Allocate local splits using the occupied centers of the original CAD lattice."""
import argparse
from functools import partial
from pathlib import Path

from _r201_seams import run
from _r206_local_turn import local_turn


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    run(parser.parse_args().output, round_number=207,
        cell_builder=partial(local_turn, center_budget=True))
