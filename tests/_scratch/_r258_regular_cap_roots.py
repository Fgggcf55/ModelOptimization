"""Seed regular dyadic root panels before spending the cap's remaining cell budget."""
import argparse
from pathlib import Path

import numpy as np

import _r196_trim_grid as grid
from _r257_cap_stations import bisect_profile, normal_profiles, run


def regular_roots(surface, bounds, count):
    us = np.linspace(*bounds[:2], 257)
    profiles = normal_profiles(surface,bounds,us)
    need = max(1, int(np.ceil(np.mean(profiles[:,-1])/grid.policy[0])))
    roots = 1 << min((need-1).bit_length(), int(count).bit_length()-1)
    print(f"CAD mean total turn {np.mean(profiles[:,-1]):.4f} degrees, {roots} regular roots")
    return bisect_profile(us,profiles,count,roots=roots)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("source", type=Path, help="R256 FBX before testing either station rule")
    args = parser.parse_args()
    run(args.source,args.output,face=26,round_number=258,station_rule=regular_roots)
