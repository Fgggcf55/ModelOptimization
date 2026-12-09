"""Move the regular roots of a trimmed strip to arc-length stations, preserving its split tree."""
import argparse
from pathlib import Path

import numpy as np

import _r196_trim_grid as grid
from _r257_cap_stations import normal_profiles
from _r269_band_stations import refined_indices, run
from _r270_opposite_band_stations import encodable_loops
from _r271_protect_band_sliver import rim_station_points


def arc_tree(surface, bounds):
    parameters = np.linspace(*bounds[:2], 513)
    profiles = normal_profiles(surface, bounds, parameters)
    required = max(1, int(np.ceil(profiles[:, -1].mean() / grid.policy[0])))
    root_count = 1 << (required - 1).bit_length()
    indices = refined_indices(parameters, profiles, root_count)
    centerline, lo, hi = grid.C._iso(surface, bounds, 0, 0.5)
    roots = grid.C._parameters(centerline, root_count, lo, hi)
    stops = np.interp(parameters[indices], np.linspace(lo, hi, root_count + 1), roots)
    print(f"{root_count} arc-length root intervals, {len(stops)-1} leaves")
    return stops[1:-1]


def experiment(prior, output, *, face, round_number):
    run(prior, output, face=face, round_number=round_number, station_rule=arc_tree,
        prepare_export=encodable_loops, cut_rule=rim_station_points)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("prior", type=Path)
    args = parser.parse_args()
    experiment(args.prior, args.output, face=21, round_number=307)
