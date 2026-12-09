"""Bisect existing editable isoparametric edges bordering over-limit display polygons."""
import argparse
from pathlib import Path

import numpy as np

import _r196_trim_grid as grid
from _hull4_peak_faces import locate_peaks
from _r220_boundary_strips import boundary_incidence, edge_uses
from _r228_peak_loops import LIMIT
from _r230_root_strips import export_and_compare, load_prior


def run(prior,output,round_number=292):
    xyz,rows,owners=load_prior(prior)
    peaks=locate_peaks(prior,[xyz[r] for r in rows],owners,LIMIT)
    targets=sorted({(f,i) for _,f,i,_,_ in peaks})
    new=list(xyz)
    splits={}
    affected=sorted({f for f,_ in targets})
    assert affected and set(affected)<=set((23,26,27,28))
    for face in affected:
        surface,bounds,*_=grid.faces[face-1]
        own=[r for r,o in zip(rows,owners,strict=True) if o==face-1]
        uses=edge_uses(own)
        ids=np.unique(np.concatenate(own))
        uv,=grid.C._surface_uv(surface,bounds,[xyz[ids]])
        coord=dict(zip(ids,np.asarray(uv),strict=True))
        selected=0
        for f,i in targets:
            if f!=face:
                continue
            for a,b in edge_uses([rows[i]]):
                if (b,a) not in uses or (a,b) in splits:
                    continue
                p,q=coord[a],coord[b]
                if abs(p[0]-q[0])>1e-6 or abs(p[1]-q[1])<1e-5:
                    continue
                sample=surface.Value(*((p+q)*.5)).Coord()
                splits[a,b]=splits[b,a]=len(new)
                new.append(sample)
                selected+=1
        print(f'Face {face}: {selected} internal CAD isoparametric edge midpoints')
    assert splits
    after=[]
    for row in rows:
        new_row=[]
        for a,b in zip(row,np.roll(row,-1)):
            new_row.append(a)
            if (a,b) in splits:
                new_row.append(splits[a,b])
        after.append(new_row)
    points=np.array(new)
    np.testing.assert_array_equal(points[:len(xyz)],xyz)
    for old,subdivided in zip(rows,after,strict=True):
        assert [k for k in subdivided if k<len(xyz)]==old
    print(f'{len(new)-len(xyz)} new internal controls; zero new rim controls; retained {len(rows)} polygons')
    export_and_compare(output,prior,round_number,points,after,owners,[xyz[r] for r in rows],owners,{},
                       score_faces=(26,28,23,27,24,25),patch_faces=affected,error_face=affected[0])
    path=output/f'hull4-r{round_number}-ngons.fbx'
    for face in range(1,len(grid.faces)+1):
        assert boundary_incidence(prior,owners,face)==boundary_incidence(path,owners,face)
    print('Verified all 31 boundary incidences')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('prior',type=Path)
    args=parser.parse_args()
    run(args.prior,args.output)
