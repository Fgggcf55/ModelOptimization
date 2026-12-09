"""Lay the thin band between the actual terminal stations of its two adjoining CAD faces."""
import argparse
from pathlib import Path

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.TopoDS import TopoDS
from shapely.geometry import Polygon
from shapely import union_all

import _r196_trim_grid as grid
from _r220_boundary_strips import boundary, boundary_incidence, edge_uses
from _r221_sync_curve import CurveSync
from _r230_root_strips import export_and_compare, load_prior
from _r231_insert_stations import split_outer_loop
from _r242_native_rail import ordered_fit
from _r241_order_controls import curve_stations
from _r248_face_eight import rim


def fit_chain(xyz,rows,key,curve,*,retain_end_controls=False):
    cycle=rim(rows)
    start,end=[int(np.argmin(np.linalg.norm(xyz[cycle]-curve.Value(t).Coord(),axis=1)))
               for t in (curve.FirstParameter(),curve.LastParameter())]
    choices=[]
    for direction in (1,-1):
        chain=[cycle[(start+direction*i)%len(cycle)]
               for i in range((direction*(end-start))%len(cycle)+1)]
        params,gaps=curve_stations(key,xyz[chain])
        choices.append((max(gaps),chain,params))
    (gap,chain,params),other=sorted(choices,key=lambda item:item[0])
    assert gap < .1*other[0]
    # An old trim-cap control can project onto the final parameter within
    # CAD precision. Exclude it from station matching, keep it in the FBX rim.
    tol=1e-8*(curve.LastParameter()-curve.FirstParameter())
    params=np.asarray(params)
    keep=np.r_[True,(params[1:-1]>params[0]+tol)&(params[1:-1]<params[-1]-tol),True]
    assert np.all(np.diff(params[keep])>0)
    return chain if retain_end_controls else np.asarray(chain)[keep].tolist()


def stations(xyz,rows,owners,face,key):
    neighbor, = CurveSync(key).faces - {face}
    curve = BRepAdaptor_Curve(TopoDS.Edge_s(grid.edges.FindKey(key)))
    own = [r for r,o in zip(rows,owners) if o+1==face]
    other = [r for r,o in zip(rows,owners) if o+1==neighbor]
    mine = fit_chain(xyz,own,key,curve)
    theirs = fit_chain(xyz,other,key,curve)
    rail = set(theirs)
    uses = edge_uses(other)
    terminals = {a for a,b in uses if a in rail and b not in rail and (b,a) in uses}
    candidates = [k for k in theirs[1:-1] if k in terminals]
    assert candidates and len(candidates)<=len(mine)-2
    cost = ((xyz[candidates,None]-xyz[np.asarray(mine[1:-1])[None,:]])**2).sum(2)
    match = ordered_fit(cost)
    selected = np.asarray(mine)[match+1]
    surface,bounds,*_ = grid.faces[face-1]
    uv,=grid.C._surface_uv(surface,bounds,[xyz[selected]])
    print(f'Edge {key}, faces {face}/{neighbor}: {len(candidates)} terminal stations, '
          f'{sum(a==b for a,b in zip(candidates,selected))} share existing indices; '
          f'maximum endpoint difference {np.sqrt(cost[np.arange(len(match)),match].max()):.5f} mm')
    return selected,np.asarray(uv)


def run(prior,output,round_number=299,face=4,rails=(11,13),axis=1):
    xyz,rows,owners = load_prior(prior)
    paths=[]
    for key in rails:
        ids,uv=stations(xyz,rows,owners,face,key)
        order=np.argsort(uv[:,axis])
        paths.append((ids[order],uv[order,axis]))
    (a,ua),(b,ub)=sorted(paths,key=lambda p:len(p[0]))
    matches=ordered_fit((ua[:,None]-ub[None,:])**2)
    chords=list(zip(a,b[matches],strict=True))
    own=[r for r,o in zip(rows,owners) if o+1==face]
    cells=split_outer_loop(own,chords)
    assert boundary(own)==boundary(cells)
    uv=grid.C._surface_uv(*grid.faces[face-1][:2],[xyz[r] for r in cells])
    shapes=[Polygon(p) for p in uv]
    assert all(p.is_valid and p.area>0 for p in shapes)
    assert abs(sum(p.area for p in shapes)-union_all(shapes).area)<1e-8
    i=int(np.flatnonzero(owners==face-1)[0])
    others=[r for r,o in zip(rows,owners) if o+1!=face]
    result=others[:i]+cells+others[i:]
    labels=np.insert(owners[owners!=face-1],i,[face-1]*len(cells))
    print(f'Face {face}: {len(own)} -> {len(cells)} polygons; zero new or moved control points')
    export_and_compare(output,prior,round_number,xyz,result,labels,[xyz[r] for r in rows],owners,{},
                       score_faces=(4,10,8,3,6,5,7,1),patch_faces=(face,),error_face=face)
    path=output/f'hull4-r{round_number}-ngons.fbx'
    for f in range(1,len(grid.faces)+1):
        assert boundary_incidence(prior,owners,f)==boundary_incidence(path,labels,f)
    print('Verified all 31 boundary incidences')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('prior',type=Path)
    args=parser.parse_args()
    run(args.prior,args.output)
