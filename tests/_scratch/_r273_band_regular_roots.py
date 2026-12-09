"""Keep a regular native base grid before angular refinement on a trimmed CAD band."""
import argparse
from pathlib import Path

import numpy as np

import _r196_trim_grid as grid
from _r257_cap_stations import normal_profiles
from _r269_band_stations import refined_indices, run
from _r270_opposite_band_stations import encodable_loops
from _r271_protect_band_sliver import rim_station_points


def regular_stations(surface,bounds):
    us=np.linspace(*bounds[:2],513)
    profiles=normal_profiles(surface,bounds,us)
    required=max(1,int(np.ceil(np.mean(profiles[:,-1])/grid.policy[0])))
    roots=1<<(required-1).bit_length()
    stops=refined_indices(us,profiles,roots)
    print(f"{roots} regular root intervals; {len(stops)-1} final angular bands",us[stops[1:-1]].round(6))
    return us[stops[1:-1]]


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("prior",type=Path)
    args=parser.parse_args()
    run(args.prior,args.output,face=29,round_number=273,station_rule=regular_stations,
        prepare_export=encodable_loops,cut_rule=rim_station_points)
