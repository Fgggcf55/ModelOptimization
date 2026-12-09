"""Verify the same arc-length root rule on the opposite trimmed strip."""
import argparse
from pathlib import Path

from _r307_trimmed_band_arc_roots import experiment


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("prior", type=Path)
    args = parser.parse_args()
    experiment(args.prior, args.output, face=29, round_number=308)
