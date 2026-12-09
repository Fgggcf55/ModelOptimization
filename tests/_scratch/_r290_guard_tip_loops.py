"""Score actual cyclic starts of the remaining over-limit tip polygons, keeping every editable edge."""
import argparse
from pathlib import Path

import numpy as np

import _r196_trim_grid as grid
from _r220_boundary_strips import boundary_incidence
from _r228_peak_loops import reorder
from _r230_root_strips import export_and_compare,load_prior


def run(prior,output,*,round_number=290):
    xyz,rows,owners=load_prior(prior)
    affected=[]
    result=reorder(xyz,rows,owners,prior=prior,targets=affected)
    assert affected and all(face in (23,26,27,28) for face,_ in affected)
    for before,after in zip(rows,result,strict=True):
        start=before.index(after[0])
        np.testing.assert_array_equal(after,before[start:]+before[:start])
    faces=sorted(set(face for face,_ in affected))
    print("Targets",affected,"0 new or moved controls")
    export_and_compare(output,prior,round_number,xyz,result,owners,[xyz[r] for r in rows],owners,{},
                       score_faces=(26,28,23,27,24,25),patch_faces=faces,error_face=faces[0])
    path=output/f'hull4-r{round_number}-ngons.fbx'
    for f in range(1,len(grid.faces)+1):
        assert boundary_incidence(prior,owners,f)==boundary_incidence(path,owners,f)
    print("Verified boundary incidence on all 31 faces")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("prior",type=Path)
    args=parser.parse_args()
    run(args.prior,args.output)
