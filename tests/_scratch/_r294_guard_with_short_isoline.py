"""Split an over-limit polygon once along an existing constant-V station and grade both pieces."""
import argparse
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np
from shapely.geometry import Polygon

import _r196_trim_grid as grid
from _hull4_peak_faces import locate_peaks
from _hull4_triangle_grade import gap
from _r220_boundary_strips import boundary, boundary_incidence
from _r228_peak_loops import LIMIT
from _r230_root_strips import export_and_compare, load_prior
from _r256_guarded_cap import write_mesh


def isoline_pairs(row,uv,*,allow_oblique=False):
    polygon=Polygon(uv)
    choices=[]
    for a,p in enumerate(uv):
        for b in range(a+2,len(row)):
            q=uv[b]
            if (a==0 and b==len(row)-1) or abs(p[0]-q[0])<1e-6:
                continue
            if not allow_oblique and abs(p[1]-q[1])>1e-6:
                continue
            first=list(range(a,b+1))
            second=list(range(b,len(row)))+list(range(a+1))
            halves=[Polygon(uv[k]) for k in (first,second)]
            if not all(h.is_valid and h.area>1e-8 for h in halves):
                continue
            if halves[0].union(halves[1]).symmetric_difference(polygon).area>1e-8:
                continue
            choices.append(([row[k] for k in first],[row[k] for k in second]))
    return choices


def options(prior,tmp,xyz,surface,pairs):
    halves=[part for pair in pairs for part in pair]
    request=tmp/'request.json'
    request.write_text(json.dumps([list(map(int,half)) for half in halves]))
    result=tmp/'triangles.json'
    blender_script=Path(__file__).with_name('_r294_tip_chord_loops.py')
    subprocess.run(['blender','-b','--python-exit-code','1','-P',str(blender_script),'--',
                    str(prior),str(request),str(result)],check=True)
    all_tris=json.loads(result.read_text())
    ranked=[]
    for half,starts in zip(halves,all_tris,strict=True):
        ring=xyz[half]
        tris=ring[np.asarray(starts)]
        probes=np.concatenate([tris.mean(axis=2,keepdims=True),(tris+np.roll(tris,-1,axis=2))*.5],axis=2)
        unique,inv=np.unique(probes.reshape(-1,3),axis=0,return_inverse=True)
        errors=gap(surface,unique)[inv].reshape(probes.shape[:-1]).max(axis=(1,2))
        ranked.append([(float(d),np.roll(half,-k).tolist()) for k,d in enumerate(errors)])
    trials=[]
    for left,right in zip(ranked[::2],ranked[1::2],strict=True):
        for e,a in left:
            for d,b in right:
                trials.append((max(d,e),[a,b]))
    return sorted(trials,key=lambda item:item[0])


def run(prior,output,round_number=294,*,allow_oblique=False):
    xyz,rows,owners=load_prior(prior)
    peaks=locate_peaks(prior,[xyz[r] for r in rows],owners,LIMIT)
    targets=sorted({(i,f) for _,f,i,_,_ in peaks},reverse=True)
    assert targets
    result=list(rows)
    labels=owners.tolist()
    changed=[]
    with TemporaryDirectory() as work:
        tmp=Path(work)
        for index,face in targets:
            surface,bounds,*_=grid.faces[face-1]
            row=rows[index]
            uv,=grid.C._surface_uv(surface,bounds,[xyz[row]])
            pairs=isoline_pairs(row,np.asarray(uv),allow_oblique=allow_oblique)
            if not pairs:
                print(f'Face {face}, polygon {index}: no eligible constant-V chord')
                continue
            previous=max(item[0] for item in peaks if item[2]==index)
            for worst,pieces in options(prior,tmp,xyz,surface,pairs):
                if worst>=previous-1e-6:
                    break
                candidate=result[:index]+pieces+result[index+1:]
                try:
                    write_mesh(tmp/'checked.fbx',prior.parent/'hull4-def9.glb',xyz,candidate)
                except ValueError as exc:
                    if 'float32 精度检查失败' not in str(exc) and '三角化' not in str(exc):
                        raise
                    continue
                assert boundary(pieces)==boundary([row])
                print(f'Face {face}, polygon {index}: {len(pairs)} eligible CAD ring chords; prior peak {previous:.5f}, chosen owning-surface peak {worst:.5f} mm')
                result=candidate
                labels.insert(index,face-1)
                changed.append(face)
                break
    print(f'{len(changed)} added local chords, zero new or moved controls')
    assert changed
    labels=np.asarray(labels)
    export_and_compare(output,prior,round_number,xyz,result,labels,[xyz[r] for r in rows],owners,{},
                       score_faces=(26,28,23,27,24,25),patch_faces=sorted(set(changed)),error_face=changed[-1])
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
