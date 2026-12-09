"""Refine arc root intervals from the control polygon over each Greville window."""
import argparse
from pathlib import Path

import numpy as np

import _r196_trim_grid as grid
from _r251_native_long_rail import monotone_rail
from _r267_exact_cap_stations import run


def window_stations(surface,bounds,count):
    roots=grid.C._axis_count(surface,bounds,0,grid.policy,128)
    curve,a,b=grid.C._iso(surface,bounds,0,.5)
    base=grid.C._parameters(curve,roots,a,b)
    poles,greville=grid.C._control_net(surface)
    # With sparse poles the enclosing window can retain the same reading
    # after a split. Use the two levels of the existing CAD net subdivision.
    stops=grid.C._net_split(base,poles,greville,grid.policy[0],2)
    print(f"Greville-window control-net turn: {roots} roots, {len(stops)-1} strips",np.round(stops,7))
    return stops[1:-1]


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("prior",type=Path)
    args=parser.parse_args()
    run(args.prior,args.output,face=26,rails=(98,70),round_number=286,station_rule=window_stations,trace=monotone_rail)
