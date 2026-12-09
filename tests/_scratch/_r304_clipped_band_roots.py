"""Stop center-arc root subdivision when each clipped CAD control net meets the frozen angle."""
import argparse
from pathlib import Path

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.TopoDS import TopoDS

import _r196_trim_grid as grid
from _r230_root_strips import accumulated_turn
from _r235_transfer_strips import run
from _r251_native_long_rail import monotone_rail
from _r281_clipped_control_cap import control_stations


def clipped_stations(xyz,rows,owners,face,rails):
    surface,bounds,*_=grid.faces[face-1]
    group=[r for r,o in zip(rows,owners) if o+1==face]
    curve=BRepAdaptor_Curve(TopoDS.Edge_s(grid.edges.FindKey(rails[0])))
    chain,_,_=monotone_rail(xyz,group,rails[0],curve)
    uv,=grid.C._surface_uv(surface,bounds,[xyz[[chain[0],chain[-1]]]])
    lo,hi=sorted(np.asarray(uv)[:,0])
    roots=int(np.ceil(accumulated_turn(surface,bounds,lo,hi).mean()/grid.policy[0]))
    return control_stations(surface,(lo,hi,*bounds[2:]),len(group),roots=max(1,roots))


def experiment(prior,output,round_number=304,face=10,rails=(11,7)):
    run(prior,output,face=face,rails=rails,axis=0,
        stations_from=lambda p,r,o:clipped_stations(p,r,o,face,rails),round_number=round_number,
        score_faces=tuple(dict.fromkeys((face,4,7,8,9,10,1,5,24,25))))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('prior',type=Path)
    args=parser.parse_args()
    experiment(args.prior,args.output)
