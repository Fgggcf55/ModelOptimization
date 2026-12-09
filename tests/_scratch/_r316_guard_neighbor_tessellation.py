"""Recover the curve-error ceiling after a shared station changes the neighboring FBX tessellation."""
import argparse
from pathlib import Path

from _r290_guard_tip_loops import run


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('prior', type=Path)
    args = parser.parse_args()
    run(args.prior, args.output, round_number=316)
