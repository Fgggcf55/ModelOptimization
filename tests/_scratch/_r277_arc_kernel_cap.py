"""Place the kernel's primary intervals at equal center-isocurve arc length."""
import argparse
from functools import partial
from pathlib import Path

from _r267_exact_cap_stations import run
from _r276_kernel_cap_roots import kernel_stations

arc_kernel_stations = partial(kernel_stations, arc_roots=True)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("prior", type=Path)
    args = parser.parse_args()
    run(args.prior, args.output, round_number=277, station_rule=arc_kernel_stations)
