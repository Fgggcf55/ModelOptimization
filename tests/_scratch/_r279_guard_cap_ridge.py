"""Limit cap display error by moving the affected interior ridge point along its CAD isocurve."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

import _r196_trim_grid as grid
from _hull4_peak_faces import locate_peaks
from _hull4_triangle_grade import gap
from _r220_boundary_strips import boundary, boundary_incidence
from _r220_strip_score import tessellation
from _r228_peak_loops import LIMIT
from _r230_root_strips import export_and_compare, load_prior
from _r256_guarded_cap import write_mesh


def ridge_control(prior, xyz, rows, owners, face):
    rings=[xyz[r] for r in rows]
    peaks=locate_peaks(prior,rings,owners,LIMIT)
    assert peaks and all(entry[1]==face for entry in peaks)
    group=[r for r,o in zip(rows,owners,strict=True) if o+1==face]
    rim={v for edge in boundary(group) for v in edge}
    triangles,_=tessellation(prior,rings)
    controls=set()
    for _,_,poly,tri,probe in peaks:
        assert probe>0, "Expected the peak on a display edge"
        edge=triangles[tri][[(probe-1)%3,probe%3]]
        for p in edge:
            vertex=rows[poly][np.argmin(np.linalg.norm(rings[poly]-p,axis=1))]
            if vertex not in rim:
                controls.add(vertex)
    vertex,=controls
    affected=np.array([i for i,r in enumerate(rows) if vertex in r])
    assert np.all(owners[affected]+1==face)
    return vertex,affected


def run(prior,output,*,face=23,round_number=279):
    xyz,rows,owners=load_prior(prior)
    vertex,affected=ridge_control(prior,xyz,rows,owners,face)
    surface,bounds,*_=grid.faces[face-1]
    (uv,),=grid.C._surface_uv(surface,bounds,[[xyz[vertex]]])
    u,v=uv
    start=(v-bounds[2])/(bounds[3]-bounds[2])
    points=xyz.copy()
    scores=[]
    with TemporaryDirectory() as tmp:
        path=Path(tmp)/"ridge.fbx"
        for fraction in np.unique(np.r_[np.linspace(.25,.75,9),start]):
            if abs(fraction-start)<1e-8:
                points[vertex]=xyz[vertex]
            else:
                points[vertex]=surface.Value(u,bounds[2]+fraction*(bounds[3]-bounds[2])).Coord()
            try:
                write_mesh(path,prior.parent/"hull4-def9.glb",points,rows)
            except ValueError as exc:
                if "float32 精度检查失败" not in str(exc):
                    raise
                continue
            tris,polys=tessellation(path,[points[r] for r in rows])
            local=tris[np.isin(polys,affected)]
            probes=np.unique(np.vstack((local.mean(axis=1),((local+np.roll(local,-1,axis=1))*.5).reshape(-1,3))),axis=0)
            dist=gap(surface,probes)
            scores.append((float(max(dist)),abs(fraction-start),fraction,points[vertex].copy()))
            print(f"Ridge {vertex}, normalized V {fraction:.6f}, worst owning-surface display probe {max(dist):.6f} mm")
    peak,_,best,point=min(scores,key=lambda score:score[:2])
    points[vertex]=point
    print(f"Ridge at U {u:.7f}: V {start:.6f} -> {best:.6f}; peak {peak:.6f} mm; "
          f"3D shift {np.linalg.norm(point-xyz[vertex]):.6f} mm, 0 new rim points")
    export_and_compare(output,prior,round_number,points,rows,owners,[xyz[r] for r in rows],owners,{},
                       score_faces=(face,27 if face==23 else 23,26,28,24,25),patch_faces=(face,),error_face=face)
    path=output/f"hull4-r{round_number}-ngons.fbx"
    for f in range(1,len(grid.faces)+1):
        assert boundary_incidence(prior,owners,f)==boundary_incidence(path,owners,f)
    print("All 31 boundary incidences preserved")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("prior",type=Path)
    args=parser.parse_args()
    run(args.prior,args.output)
