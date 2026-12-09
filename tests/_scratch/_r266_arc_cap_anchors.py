"""Generate end-patch station targets on a CAD arc-length grid, keeping both rims fixed."""
import argparse
from pathlib import Path

import numpy as np

import _r196_trim_grid as grid
from _r242_native_rail import ordered_fit
from _r257_cap_stations import normal_profiles, bisect_profile
from _r265_cap_rail_anchors import rail, run


def arc_stations(surface,bounds,count):
    curve,lo,hi = grid.C._iso(surface,bounds,0,.5)
    us = grid.C._parameters(curve,256,lo,hi)
    turns = normal_profiles(surface,bounds,us)
    need = max(1,int(np.ceil(np.mean(turns[:,-1])/grid.policy[0])))
    roots = 1 << min((need-1).bit_length(),int(count).bit_length()-1)
    print(f"CAD mean normal turn {np.mean(turns[:,-1]):.5f} degrees; {roots} arc-length root intervals")
    return bisect_profile(us,turns,count,roots=roots)


def arc_pairs(xyz,rows,owners,face,neighbor,rails):
    source = [r for r,o in zip(rows,owners,strict=True) if o+1==face]
    surface,bounds,*_ = grid.faces[face-1]
    target = arc_stations(surface,bounds,len(source))
    chosen = []
    coordinates = []
    for key in rails:
        ids,us = rail(xyz,source,surface,bounds,key)
        indices = 1 + ordered_fit((target[:,None]-us[None,1:-1])**2)
        chosen.append(ids[indices])
        coordinates.append(us[indices])
    print("Maximum U displacement at the two rails",np.max(np.abs(np.asarray(coordinates)-target),axis=1))
    return list(zip(*chosen,strict=True)), np.mean(coordinates,axis=0)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("prior",type=Path, help="R264, before either 15-strip station experiment")
    args=parser.parse_args()
    run(args.prior,args.output,round_number=266,pair_rule=arc_pairs,check_rotations=True)
