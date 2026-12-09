"""Recursively split a narrow CAD band where its native normal turn exceeds the angular policy."""
import argparse
from pathlib import Path

import numpy as np
from shapely import union_all
from shapely.geometry import Polygon

import _r196_trim_grid as grid
from _r220_boundary_strips import boundary_incidence, edge_uses
from _r230_root_strips import export_and_compare, load_prior
from _r231_insert_stations import split_outer_loop
from _r249_native_strip_spacing import cut_stations
from _r257_cap_stations import normal_profiles


def refined_indices(us,turns,roots):
    assert roots>0 and (len(us)-1)%roots==0
    stops=list(range(0,len(us),(len(us)-1)//roots))
    while True:
        costs=[max(turns[:,b]-turns[:,a]) for a,b in zip(stops,stops[1:])]
        index=int(np.argmax(costs))
        if costs[index]<=grid.policy[0]:
            break
        a,b=stops[index:index+2]
        assert b-a>=2
        stops.insert(index+1,(a+b)//2)
    return stops


def angular_stations(surface,bounds):
    us=np.linspace(*bounds[:2],513)
    turns=normal_profiles(surface,bounds,us)
    stops=refined_indices(us,turns,roots=1)
    print("Integrated profile turns",turns[:,-1].round(3),"native intervals",len(stops)-1,
          "interior stations",us[stops[1:-1]].round(6))
    return us[stops[1:-1]]


def run(prior, output, *, face=21, round_number=269, station_rule=angular_stations, prepare_export=None, cut_rule=None):
    xyz,rows,owners=load_prior(prior)
    selected=np.flatnonzero(owners==face-1)
    group=[rows[i] for i in selected]
    # Preserve isolated, inconsistently wound cap triangles as exported. Their
    # edge order cannot define an oriented strip boundary.
    all_edges=edge_uses(group)
    connected=[i for i in selected if any(edge[::-1] in all_edges for edge in edge_uses([rows[i]]))]
    isolated=sorted(set(selected)-set(connected))
    print(f"{len(connected)} strip polygons, {len(isolated)} isolated controls retained")
    group=[rows[i] for i in connected]
    surface,bounds,*_=grid.faces[face-1]
    stops=station_rule(surface,bounds)
    if cut_rule is None:
        points,inserts,chords=cut_stations(xyz,group,surface,bounds,stops)
    else:
        points,inserts,chords=cut_rule(xyz,group,surface,bounds,stops,[rows[i] for i in isolated])
    expanded=[[v for a,b in zip(row,np.roll(row,-1)) for v in (a,*inserts.get((a,b),()))] for row in rows]
    cells=split_outer_loop([expanded[i] for i in connected],chords)
    assert len(cells)==len(stops)+1
    patches=[Polygon(u) for u in grid.C._surface_uv(surface,bounds,[points[r] for r in cells])]
    assert all(p.is_valid and p.area>0 for p in patches)
    assert abs(sum(p.area for p in patches)-union_all(patches).area)<1e-8
    cells.extend(expanded[i] for i in isolated)
    final=[r for r,o in zip(expanded,owners,strict=True) if o+1!=face]
    final[selected[0]:selected[0]]=cells
    labels=np.insert(owners[owners!=face-1],selected[0],[face-1]*len(cells))
    print(f"{len(points)-len(xyz)} new points on existing rim segments, no old point moved")
    if prepare_export is not None:
        prepare_export(prior,points,final,labels,face)
    export_and_compare(output,prior,round_number,points,final,labels,[xyz[r] for r in rows],owners,{},
                       score_faces=(face,29 if face==21 else 21,10,5,24,25),patch_faces=(face,),error_face=face)
    path=output/f"hull4-r{round_number}-ngons.fbx"
    for f in range(1,len(grid.faces)+1):
        old=boundary_incidence(prior,owners,f)
        actual=boundary_incidence(path,labels,f)
        if old is None:
            assert actual is None
            continue
        expected={}
        for (a,b),incidence in old.items():
            chain=[a,*inserts.get((a,b),()),b]
            expected.update(dict.fromkeys(zip(chain,chain[1:]),incidence))
        assert actual==expected, f
    print("Verified boundary incidence after subdivision for all 31 faces")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("prior",type=Path)
    args=parser.parse_args()
    run(args.prior,args.output)
