"""Apply the same center-arc and clipped-control criterion independently to three neighboring bands."""
import argparse
from pathlib import Path

import numpy as np
from shapely.geometry import Polygon
from shapely import union_all

import _r196_trim_grid as grid
from _r201_seams import verify
from _r220_boundary_strips import boundary, boundary_incidence
from _r230_root_strips import export_and_compare, load_prior
from _r231_insert_stations import insert_rails,split_outer_loop
from _r251_native_long_rail import monotone_rail
from _r298_rectangular_cad_grid import expand
from _r304_clipped_band_roots import clipped_stations


def pave(xyz,rows,owners,face,rails,*,axis=0,station_rule=clipped_stations):
    stops=station_rule(xyz,rows,owners,face,rails)
    updated,cuts,inserts,expected=insert_rails(xyz,rows,owners,len(stops)+1,face=face,rails=rails,
                                              axis=axis,stations=stops,trace=monotone_rail)
    expanded=expand(rows,inserts)
    group=[r for r,o in zip(expanded,owners) if o+1==face]
    cells=split_outer_loop(group,cuts)
    assert boundary(group)==boundary(cells)
    uv=grid.C._surface_uv(*grid.faces[face-1][:2],[updated[r] for r in cells])
    shapes=[Polygon(p) for p in uv]
    assert all(p.is_valid and p.area>0 for p in shapes)
    assert abs(sum(p.area for p in shapes)-union_all(shapes).area)<1e-8
    at=int(np.flatnonzero(owners==face-1)[0])
    result=[r for r,o in zip(expanded,owners) if o+1!=face]
    result[at:at]=cells
    labels=np.insert(owners[owners!=face-1],at,[face-1]*len(cells))
    print(f'Face {face}: {len(group)} -> {len(cells)} panels, {len(updated)-len(xyz)} new shared controls')
    return updated,result,labels,expected


def run(prior,output,round_number=305,*,targets=None,axis=0,station_rule=clipped_stations,error_face=7):
    original,old,previous=load_prior(prior)
    xyz,rows,owners=original,old,previous
    expected={}
    if targets is None:
        targets={7:(16,1),8:(13,5),9:(14,3)}
    for face,rails in targets.items():
        xyz,rows,owners,pairs=pave(xyz,rows,owners,face,rails,axis=axis,station_rule=station_rule)
        expected.update(pairs)
    np.testing.assert_array_equal(xyz[:len(original)],original)
    verify(rows,xyz,owners,expected)
    export_and_compare(output,prior,round_number,xyz,rows,owners,[original[r] for r in old],previous,expected,
                       score_faces=(7,8,9,10,4,5,1,24,25),patch_faces=(1,2,4,5,7,8,9,10),error_face=error_face)
    path=output/f'hull4-r{round_number}-ngons.fbx'
    for f in range(1,len(grid.faces)+1):
        before=boundary_incidence(prior,previous,f)
        after=boundary_incidence(path,owners,f)
        if before is None:
            assert after is None
            continue
        for state in set(before.values()) | set(after.values()):
            if state!=(1,0):
                assert sum(v==state for v in before.values())==sum(v==state for v in after.values()),(f,state)
        if f not in targets:
            a=[r for r,o in zip(old,previous) if o+1==f]
            b=[r for r,o in zip(rows,owners) if o+1==f]
            for left,right in zip(a,b,strict=True):
                assert left==[v for v in right if v<len(original)]
    print('Verified all 31 face boundary states and unaffected editable loops')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('prior',type=Path)
    args=parser.parse_args()
    run(args.prior,args.output)
