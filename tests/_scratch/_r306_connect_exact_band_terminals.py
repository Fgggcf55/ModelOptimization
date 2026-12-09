"""Continue the adjoining longitudinal partitions across each narrow transverse CAD band."""
import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.TopoDS import TopoDS
from shapely.geometry import Polygon
from shapely import union_all

import _r196_trim_grid as grid
from _r201_seams import verify
from _r220_boundary_strips import boundary, boundary_incidence, edge_uses
from _r221_sync_curve import CurveSync
from _r230_root_strips import export_and_compare, load_prior
from _r231_insert_stations import split_outer_loop


def ends(xyz,rows,owners,face,key):
    sides=CurveSync(key).faces
    other,=sides-{face}
    own,adjacent=([r for r,o in zip(rows,owners) if o+1==f] for f in (face,other))
    graph=defaultdict(list)
    common=boundary(own).intersection((b,a) for a,b in boundary(adjacent))
    for a,b in common:
        graph[a].append(b)
        graph[b].append(a)
    endpoints=[k for k,v in graph.items() if len(v)==1]
    assert len(endpoints)==2 and all(1<=len(v)<=2 for v in graph.values())
    curve=BRepAdaptor_Curve(TopoDS.Edge_s(grid.edges.FindKey(key)))
    position=curve.Value(curve.FirstParameter()).Coord()
    start=min(endpoints,key=lambda v:np.linalg.norm(xyz[v]-position))
    chain=[start]
    while len(chain)<len(graph):
        nxt,=[k for k in graph[chain[-1]] if len(chain)==1 or k!=chain[-2]]
        chain.append(nxt)
    assert chain[-1] in endpoints
    verify(rows,xyz,owners,{key:(sides,xyz[chain])})
    uses=edge_uses(adjacent)
    active={a for a,b in uses if a in graph and b not in graph and (b,a) in uses}
    selected=[v for v in chain[1:-1] if v in active]
    uv,=grid.C._surface_uv(*grid.faces[face-1][:2],[xyz[selected]])
    order=np.argsort(np.asarray(uv)[:,1])
    assert np.all(np.diff(np.asarray(uv)[order,1])>0)
    return np.asarray(selected)[order].tolist()


def run(prior,output,round_number=306):
    xyz,old,old_owners=load_prior(prior)
    rows,owners=old,old_owners
    for face,rails in ((4,(11,13)),(5,(14,16))):
        a,b=[ends(xyz,rows,owners,face,key) for key in rails]
        group=[r for r,o in zip(rows,owners) if o+1==face]
        cells=split_outer_loop(group,list(zip(a,b,strict=True)))
        assert boundary(group)==boundary(cells)
        rings=grid.C._surface_uv(*grid.faces[face-1][:2],[xyz[r] for r in cells])
        polys=[Polygon(p) for p in rings]
        assert all(p.is_valid and p.area>0 for p in polys)
        assert abs(sum(p.area for p in polys)-union_all(polys).area)<1e-8
        at=int(np.flatnonzero(owners==face-1)[0])
        rows=[r for r,o in zip(rows,owners) if o+1!=face]
        rows[at:at]=cells
        owners=np.insert(owners[owners!=face-1],at,[face-1]*len(cells))
        print(f'Face {face}: joined {len(a)} pairs of existing neighbor terminals, {len(group)} -> {len(cells)} polygons, 0 new or moved points')
    export_and_compare(output,prior,round_number,xyz,rows,owners,[xyz[r] for r in old],old_owners,{},
                       score_faces=(4,5,7,8,9,10,1,24,25),patch_faces=(4,5),error_face=4)
    path=output/f'hull4-r{round_number}-ngons.fbx'
    for f in range(1,len(grid.faces)+1):
        assert boundary_incidence(prior,old_owners,f)==boundary_incidence(path,owners,f),f
    print('Verified all 31 boundary incidences')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('prior',type=Path)
    args=parser.parse_args()
    run(args.prior,args.output)
