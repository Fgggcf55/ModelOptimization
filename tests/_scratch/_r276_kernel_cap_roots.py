"""Refine a two-rail patch from the kernel's frozen angular grid count."""
import argparse
from pathlib import Path

import numpy as np

import _r196_trim_grid as grid
from _r257_cap_stations import normal_profiles
from _r267_exact_cap_stations import run
from _r269_band_stations import refined_indices


def kernel_stations(surface, bounds, count, *, arc_roots=False):
    roots = grid.C._axis_count(surface, bounds, 0, grid.policy, 128)
    base = np.linspace(*bounds[:2], roots+1)
    if arc_roots:
        curve, start, end = grid.C._iso(surface, bounds, 0, .5)
        base = grid.C._parameters(curve, roots, start, end)
    # Keep subsequent bisections at the native parameter midpoint of each span.
    samples = np.concatenate([np.linspace(a, b, 64, endpoint=False) for a,b in zip(base,base[1:])]+[base[-1:]])
    profiles = normal_profiles(surface, bounds, samples)
    ids = refined_indices(samples, profiles, roots)
    print(f"{roots} CAD root intervals, {len(ids)-1} refined strips; arc-length roots {arc_roots}")
    print("Native U stops", samples[ids].round(7))
    return samples[ids[1:-1]]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("prior", type=Path)
    args = parser.parse_args()
    run(args.prior, args.output, round_number=276, station_rule=kernel_stations)
