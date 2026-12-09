"""Use the clipped B-spline control-net turn to refine native arc-length root cells."""
import argparse
from pathlib import Path

import numpy as np

import _r196_trim_grid as grid
from _r267_exact_cap_stations import run


def control_stations(surface,bounds,count,*,roots=None):
    if roots is None:
        roots=grid.C._axis_count(surface,bounds,0,grid.policy,128)
    curve,a,b=grid.C._iso(surface,bounds,0,.5)
    base=grid.C._parameters(curve,roots,a,b)
    poles,greville=grid.C._control_net(surface)
    geometry=surface.Surface().Surface()
    # The tolerant face bounds may extend beyond the B-spline knot domain.
    u0,u1,v0,v1=geometry.Bounds()
    def turn(lo,hi):
        angle=grid.C._clipped_net_angle(geometry,max(lo,u0),min(hi,u1),max(bounds[2],v0),min(bounds[3],v1))
        if angle is None:
            raise ValueError("Cannot read the clipped CAD control net")
        return angle
    for depth in range(1,8):
        divided=grid.C._net_split(base,poles,greville,grid.policy[0],depth,turn)
        if max(turn(lo,hi) for lo,hi in zip(divided,divided[1:]))<=grid.policy[0]:
            break
    else:
        raise ValueError("Cap control-net turn did not converge under the frozen angle")
    print(f"CAD clipped-net turn: {roots} primary intervals, {len(divided)-1} strips at depth {depth}",
          np.round(divided,7))
    return divided[1:-1]


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("prior",type=Path)
    args=parser.parse_args()
    run(args.prior,args.output,round_number=281,station_rule=control_stations)
