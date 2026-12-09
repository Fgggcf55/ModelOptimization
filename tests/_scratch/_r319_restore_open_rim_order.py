"""Recover a single open rail where a folded, same-winding rim polygon doubles back on the strip."""
import argparse
from pathlib import Path

import numpy as np
from OCP.TopoDS import TopoDS
from OCP.BRepAdaptor import BRepAdaptor_Curve
from shapely.geometry import Polygon
from shapely import union_all

import _r196_trim_grid as grid
from _r220_boundary_strips import boundary, boundary_incidence, edge_uses
from _r230_root_strips import export_and_compare, load_prior
from _r238_rail_cells import follow_rail


def rethread(xyz, group, face, key):
    surf,bounds,*_ = grid.faces[face-1]
    users={i for i,(_,_,_,loops,_) in enumerate(grid.faces,1) if any(k==key for l in loops for k,_ in l)}
    assert users=={face}
    uses=edge_uses(group)
    strip=[row for row in group if any((b,a) in uses for a,b in edge_uses([row]))]
    isolated,=[row for row in group if row not in strip]
    ids=sorted({v for row in group for v in row})
    uv,=grid.C._surface_uv(surf,bounds,[xyz[ids]])
    coords=dict(zip(ids,uv,strict=True))
    curve=BRepAdaptor_Curve(TopoDS.Edge_s(grid.edges.FindKey(key)))
    rail,=grid.C._surface_uv(surf,bounds,[[curve.Value(t).Coord() for t in
                                         np.linspace(curve.FirstParameter(),curve.LastParameter(),17)]])
    rail=np.asarray(rail);lo,hi=sorted(rail[[0,-1],0]);v=rail[:,1].mean()
    assert np.ptp(rail[:,1])<1e-5
    assert all(lo<coords[i][0]<hi and abs(coords[i][1]-v)<1e-5 for i in isolated)
    same={edge for edge in edge_uses([isolated]) if uses[edge]>1}
    assert same and all((b,a) not in uses for a,b in same)
    prev=boundary(strip)
    candidates={i for pair in prev for i in pair}|set(isolated)
    # A curved CAD rail can project original piecewise-linear rim controls slightly inside the domain.
    chain=sorted((i for i in candidates if lo-1e-6<=coords[i][0]<=hi+1e-6 and
                  abs(coords[i][1]-v)<.01*(bounds[3]-bounds[2])),key=lambda i:coords[i][0])
    assert set(isolated)<=set(chain)
    assert np.all(np.diff([coords[i][0] for i in chain])>1e-8)
    index={vertex:i for i,vertex in enumerate(chain)}
    result=[follow_rail(row,index,chain) for row in strip]
    assert all(len(row)>=3 for row in result)
    assert {i for row in result for i in row}==set(ids)
    after=boundary(result)
    assert all((a,b) in after or (b,a) in after for a,b in zip(chain,chain[1:]))
    old_shapes=[Polygon([coords[k] for k in row]) for row in group]
    new_shapes=[Polygon([coords[k] for k in row]) for row in result]
    assert all(s.is_valid and s.area>0 for s in new_shapes)
    old_area=union_all(old_shapes);new_area=union_all(new_shapes)
    delta=old_area.symmetric_difference(new_area).area/old_area.area
    assert delta<1e-6 and abs(sum(p.area for p in new_shapes)/new_area.area-1)<1e-7
    print(f'Face {face} open edge {key}: eliminated one folded polygon, {len(same)} formerly same-winding '
          f'edges; retained all {len(chain)} rail controls; relative native footprint change {delta:.9g}')
    return result


def run(prior,output,round_number=319):
    xyz,rows,owners=load_prior(prior)
    before=[xyz[r] for r in rows]
    labels=owners.copy()
    for face,key in ((21,65),(29,103)):
        ids=np.flatnonzero(labels==face-1)
        result=rethread(xyz,[rows[i] for i in ids],face,key)
        rows=[r for r,o in zip(rows,labels) if o+1!=face]
        rows[ids[0]:ids[0]]=result
        labels=np.insert(labels[labels!=face-1],ids[0],[face-1]*len(result))
    export_and_compare(output,prior,round_number,xyz,rows,labels,before,owners,{},
                       score_faces=(21,29,24,25,10,1,5,7),patch_faces=(21,29),error_face=29)
    path=output/f'hull4-r{round_number}-ngons.fbx'
    for f in range(1,len(grid.faces)+1):
        old=boundary_incidence(prior,owners,f);new=boundary_incidence(path,labels,f)
        if f in (21,29):
            assert {k:v for k,v in old.items() if v!=(0,0)}=={k:v for k,v in new.items() if v!=(0,0)}
        else:assert new==old
    print('Shared boundary segments of all 31 faces retained, 0 new or moved points')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('prior',type=Path)
    args=parser.parse_args()
    run(args.prior,args.output)
