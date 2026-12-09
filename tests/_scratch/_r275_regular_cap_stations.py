"""Apply the regular CAD root intervals and angular stops to a two-rail end patch."""
import argparse
from pathlib import Path

from _r267_exact_cap_stations import run
from _r273_band_regular_roots import regular_stations


def cap_stations(surface, bounds, count):
    return regular_stations(surface, bounds)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("prior", type=Path)
    args = parser.parse_args()
    run(args.prior, args.output, round_number=275, station_rule=cap_stations)
