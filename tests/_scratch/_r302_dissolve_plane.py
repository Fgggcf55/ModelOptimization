"""Dissolve the internal display cuts of a single planar CAD face with one exterior ring."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from OCP.gp import gp_Pln, gp_Pnt
from shapely.geometry import Polygon
from shapely import union_all

import _r196_trim_grid as grid
from _r220_boundary_strips import boundary, boundary_incidence
from _r230_root_strips import export_and_compare, load_prior
from _r256_guarded_cap import write_mesh


def run(prior,output,round_number=302,face=20):
    xyz,rows,owners=load_prior(prior)
    plane,bounds,_,loops,_=grid.faces[face-1]
    assert isinstance(plane,gp_Pln) and len(loops)==1
    group=[r for r,o in zip(rows,owners) if o+1==face]
    outer=boundary(group)
    successor=dict(outer)
    assert len(successor)==len(outer)
    ring=[min(successor)]
    for _ in range(len(outer)-1):
        ring.append(successor[ring[-1]])
    assert len(set(ring))==len(outer) and successor[ring[-1]]==ring[0]
    uv=grid.C._surface_uv(grid.parametric_surface(face),bounds,[xyz[r] for r in [*group,ring]])
    parts=[Polygon(r) for r in uv]
    assert all(p.is_valid and p.area>0 for p in parts)
    assert parts[-1].symmetric_difference(union_all(parts[:-1])).area < 1e-7
    print(f'Planar CAD face {face}, max retained rim-to-plane distance '
          f'{max(plane.Distance(gp_Pnt(*xyz[k])) for k in ring):.6f} mm')
    at=int(np.flatnonzero(owners==face-1)[0])
    result=[r for r,o in zip(rows,owners) if o+1!=face]
    result.insert(at,ring)
    labels=np.insert(owners[owners!=face-1],at,face-1)
    with TemporaryDirectory() as tmp:
        for offset in range(len(ring)):
            result[at]=ring[offset:]+ring[:offset]
            try:
                write_mesh(Path(tmp)/'plane.fbx',prior.parent/'hull4-def9.glb',xyz,result)
            except ValueError as exc:
                if '三角化' not in str(exc) and 'float32' not in str(exc):
                    raise
            else:
                break
        else:
            raise ValueError('No encodable cyclic start for the planar outer ring')
    print(f'Face {face}: {len(group)} -> 1 editable polygon with {len(ring)} exterior segments; start {offset}; zero new or moved controls')
    export_and_compare(output,prior,round_number,xyz,result,labels,[xyz[r] for r in rows],owners,{},
                       score_faces=(20,4,3,6,10,24,25),patch_faces=(face,),error_face=face)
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
