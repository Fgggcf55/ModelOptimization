"""Dissolve the last mid-ridge divider and test each encodable cyclic start against CAD."""
import argparse
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

import _r196_trim_grid as grid
import _r227_strip_loop as loops
from _r220_boundary_strips import boundary_incidence, edge_uses
from _r228_peak_loops import rank_loops
from _r230_root_strips import export_and_compare, load_prior
from _r253_merge_cap_rows import join_rows
from _r256_guarded_cap import write_mesh


def paired_halves(points, rows, owners, face):
    indices=np.flatnonzero(owners==face-1)
    group=[rows[i] for i in indices]
    surface,bounds,*_=grid.faces[face-1]
    ids=np.unique(np.concatenate(group))
    coords,=grid.C._surface_uv(surface,bounds,[points[ids]])
    middle=(bounds[2]+bounds[3])/2
    ridge={i for i,uv in zip(ids,coords,strict=True) if abs(uv[1]-middle)<1e-6}
    uses=edge_uses(group)
    divider,=[(a,b) for a,b in uses if a<b and a in ridge and b in ridge and (b,a) in uses]
    partners=[i for i in indices if set(divider)<=set(rows[i])]
    assert len(partners)==2
    merged,=join_rows(points,[rows[i] for i in partners],face)
    return partners,merged


def run(prior,output,round_number=291):
    points,rows,owners=load_prior(prior)
    after=list(rows)
    labels=owners.copy()
    with TemporaryDirectory() as tmp:
        path=Path(tmp)/'trial.fbx'
        data=Path(tmp)/'rotations.npz'
        glb=prior.parent/'hull4-def9.glb'
        for face in (26,28):
            (i,j),merged=paired_halves(points,after,labels,face)
            del after[j]
            labels=np.delete(labels,j)
            after[i]=merged
            write_mesh(path,glb,points,after)
            subprocess.run(['blender','-b','--python-exit-code','1','-P',loops.__file__,'--',
                            str(path),str(i),str(data)],check=True)
            with np.load(data) as saved:
                np.testing.assert_array_equal(merged,saved['ids'])
                peaks=rank_loops(points[merged],saved['triangles'])
            for shift in np.argsort(np.round(peaks,7),kind='stable'):
                after[i]=np.roll(merged,-shift).tolist()
                try:
                    write_mesh(path,glb,points,after)
                except ValueError as exc:
                    if 'float32 精度检查失败' not in str(exc):
                        raise
                    continue
                break
            else:
                raise ValueError('No encodable cyclic start')
            print(f'Face {face}: merged polygon {i}, preferred legal start {shift}, peaks {peaks.round(4)} mm')
    print('Dissolved two editable separators; zero new or moved controls')
    export_and_compare(output,prior,round_number,points,after,labels,[points[r] for r in rows],owners,{},
                       score_faces=(26,28,23,27,24,25),patch_faces=(26,28),error_face=26)
    path=output/f'hull4-r{round_number}-ngons.fbx'
    for face in range(1,len(grid.faces)+1):
        assert boundary_incidence(prior,owners,face)==boundary_incidence(path,labels,face)
    print('Verified all 31 boundary incidences')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('prior',type=Path)
    args=parser.parse_args()
    run(args.prior,args.output)
