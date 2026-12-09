"""Place the existing rectangular-band refinement tree on center-arc root stations."""
import argparse
from pathlib import Path

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.TopoDS import TopoDS

import _r196_trim_grid as grid
from _r230_root_strips import accumulated_turn,root_stations
from _r235_transfer_strips import run
from _r251_native_long_rail import monotone_rail


def arc_stations(points,rows,owners,face=10,rails=(11,7),axis=0):
    surf,bounds,*_=grid.faces[face-1]
    own=[r for r,o in zip(rows,owners) if o+1==face]
    curve=BRepAdaptor_Curve(TopoDS.Edge_s(grid.edges.FindKey(rails[0])))
    chain,_,_=monotone_rail(points,own,rails[0],curve)
    uv,=grid.C._surface_uv(surf,bounds,[points[[chain[0],chain[-1]]]])
    lo,hi=sorted(np.asarray(uv)[:,axis])
    count=len(own)
    n=min(count,max(1,int(np.ceil(accumulated_turn(surf,bounds,lo,hi,axis=axis).mean()/grid.policy[0]))))
    original=root_stations(surf,bounds,lo,hi,count,axis=axis)
    fractions=(original-lo)/(hi-lo)
    central,_,_=grid.C._iso(surf,bounds,axis,.5)
    roots=grid.C._parameters(central,n,lo,hi)
    target=np.interp(fractions,np.linspace(0,1,n+1),roots)
    print(f'Face {face}: {n} primary center-arc intervals with the same {count} leaves; '
          f'maximum station-parameter shift {max(abs(target-original)):.7f}')
    return target[1:-1]


def experiment(prior,output,round_number=303,face=10,rails=(11,7),axis=0):
    run(prior,output,face=face,rails=rails,axis=axis,
        stations_from=lambda p,r,o:arc_stations(p,r,o,face,rails,axis),round_number=round_number,
        score_faces=tuple(dict.fromkeys((face,4,7,8,9,10,1,5,24,25))))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('prior',type=Path)
    args=parser.parse_args()
    experiment(args.prior,args.output)
