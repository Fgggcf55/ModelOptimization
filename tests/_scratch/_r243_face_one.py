"""Build face 1 strips with the same native-turn rule as face 10, along V."""
import argparse
from pathlib import Path

import numpy as np
from OCP.TopoDS import TopoDS

import _r196_trim_grid as grid
from _r220_boundary_strips import edge_uses
from _r221_sync_curve import curve_chain
from _r235_transfer_strips import run
from _r230_root_strips import root_stations


def station_budget(points, rows, owners):
    group = [r for r,o in zip(rows,owners,strict=True) if o==0]
    chain, *_ = curve_chain(points, group, TopoDS.Edge_s(grid.edges.FindKey(3)))
    rail=set(chain)
    uses=edge_uses(group)
    anchors={a for a,b in uses if a in rail and b not in rail and uses[b,a]}
    anchors.update([chain[0],chain[-1]])
    surface,bounds,*_ = grid.faces[0]
    uv, = grid.C._surface_uv(surface,bounds,[points[chain]])
    coords=np.asarray(uv)[:,1]
    limits=sorted(coords[[0,-1]])
    print(f"Face 1 rail carries {len(anchors)} native layout anchors")
    return surface,bounds,*limits,len(anchors)-1


def principal_stations(points, rows, owners):
    surface,bounds,lo,hi,count=station_budget(points,rows,owners)
    return root_stations(surface,bounds,lo,hi,count,axis=1)[1:-1]


def experiment(prior, output):
    run(prior,output,face=1,rails=(3,1),axis=1,stations_from=principal_stations,
        round_number=243,score_faces=(1,9,7,5,10))


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("prior",type=Path)
    args=parser.parse_args()
    experiment(args.prior,args.output)
