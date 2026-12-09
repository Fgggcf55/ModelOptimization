"""Lay out an end patch with ordered pairs of existing shared boundary vertices."""
import argparse
from pathlib import Path

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.TopoDS import TopoDS

import _r196_trim_grid as grid
from _r220_boundary_strips import boundary_incidence, edge_uses
from _r242_native_rail import ordered_fit
from _r251_native_long_rail import monotone_rail
from _r256_guarded_cap import guarded_layout
from _r257_cap_stations import normal_profiles, span_rows
from _r230_root_strips import export_and_compare, load_prior
from _r259_opposite_cap_stations import check_shared_cap_edge


def rail(points, rows, surface, bounds, key):
    curve = BRepAdaptor_Curve(TopoDS.Edge_s(grid.edges.FindKey(key)))
    chain,*_ = monotone_rail(points,rows,key,curve)
    uv, = grid.C._surface_uv(surface,bounds,[points[chain]])
    us = np.asarray(uv)[:,0]
    order = np.argsort(us)
    nodes = np.asarray(chain)[order]
    assert np.all(np.diff(us[order])>1e-9)
    return nodes,us[order]


def inherited_pairs(xyz, rows, owners, face, neighbor, rails):
    source = [r for r,o in zip(rows,owners,strict=True) if o+1==face]
    other = [r for r,o in zip(rows,owners,strict=True) if o+1==neighbor]
    surface,bounds,*_ = grid.faces[face-1]
    left,u = rail(xyz,source,surface,bounds,rails[0])
    right,v = rail(xyz,source,surface,bounds,rails[1])
    uses = edge_uses(other)
    rail_ids = set(left)
    endpoints = {a for a,b in uses if (b,a) in uses and b not in rail_ids}
    required = [i for i in range(1,len(left)-1) if left[i] in endpoints]
    print(f"Face {neighbor} supplies {len(required)} interior rail anchors")
    selected = [0,*required,len(left)-1]
    assert len(selected)-1 <= len(source)
    us = np.linspace(*bounds[:2],257)
    turns = normal_profiles(surface,bounds,us)
    while len(selected)-1 < len(source):
        choices = []
        for i,(a,b) in enumerate(zip(selected,selected[1:])):
            if b == a+1:
                continue
            cost = max(np.interp(u[b],us,line)-np.interp(u[a],us,line) for line in turns)
            mid = (u[b]+u[a])/2
            point = a+1 + int(np.argmin(abs(u[a+1:b]-mid)))
            choices.append((cost,-i,point))
        _,neg,point = max(choices)
        selected.insert(1-neg,point)
    cuts = np.array(selected[1:-1])
    target = 1+ordered_fit((u[cuts,None]-v[None,1:-1])**2)
    print("Native U on the two rails",np.round(np.column_stack((u[cuts],v[target])),5).tolist())
    return list(zip(left[cuts],right[target],strict=True)), (u[cuts]+v[target])/2


def run(prior, output, *, face=23, neighbor=25, rails=(72,70), round_number=265,
        pair_rule=inherited_pairs, check_rotations=False):
    xyz,rows,owners=load_prior(prior)
    surface,bounds,*_=grid.faces[face-1]
    own=[r for r,o in zip(rows,owners,strict=True) if o+1==face]
    ids=np.unique(np.concatenate(own))
    uv=np.asarray(grid.C._surface_uv(surface,bounds,[xyz[ids]])[0])
    middle=(bounds[2]+bounds[3])/2
    ends=[]
    for tip in bounds[:2]:
        point,=ids[(np.abs(uv[:,0]-tip)<1e-6) & (np.abs(uv[:,1]-middle)<1e-6)]
        ends.append(point)
    chords,stations=pair_rule(xyz,rows,owners,face,neighbor,rails)
    points,source,labels=span_rows(xyz,rows,owners,face,chords,stations,*ends)
    final,updated=guarded_layout(prior,points,source,labels,face,check_rotations=check_rotations)
    print(f"0 new rim points, {len(stations)} new interior ridge points; no previous point moved")
    export_and_compare(output,prior,round_number,points,final,updated,[xyz[r] for r in rows],owners,{},
                       score_faces=(face,27 if face==23 else 23,26,28,24,25),patch_faces=(face,),error_face=face)
    path=output/f"hull4-r{round_number}-ngons.fbx"
    assert check_shared_cap_edge(prior)==check_shared_cap_edge(path)
    for f in range(1,len(grid.faces)+1):
        assert boundary_incidence(prior,owners,f)==boundary_incidence(path,updated,f)
        if f!=face:
            a=[r for r,o in zip(rows,owners,strict=True) if o+1==f]
            b=[r for r,o in zip(final,updated,strict=True) if o+1==f]
            assert all(np.array_equal(x,y) for x,y in zip(a,b,strict=True))
    print("All 31 boundary incidences and all 30 other editable patches preserved")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("prior",type=Path)
    args=parser.parse_args()
    run(args.prior,args.output)
