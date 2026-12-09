"""Seed the pole strip with an angular root count on its center arc before net subdivision."""
import argparse
from pathlib import Path

import numpy as np

import _r196_trim_grid as grid
from _r251_native_long_rail import monotone_rail
from _r257_cap_stations import normal_profiles
from _r267_exact_cap_stations import run
from _r281_clipped_control_cap import control_stations


def regular_arc_stations(surface,bounds,count):
    profile=normal_profiles(surface,bounds,np.linspace(*bounds[:2],257))
    needed=max(1,int(np.ceil(np.mean(profile[:,-1])/grid.policy[0])))
    roots=1<<(needed-1).bit_length()
    return control_stations(surface,bounds,count,roots=roots)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("prior",type=Path)
    args=parser.parse_args()
    run(args.prior,args.output,face=26,rails=(98,70),round_number=288,station_rule=regular_arc_stations,trace=monotone_rail)
