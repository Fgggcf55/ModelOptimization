"""Change only the cyclic starts of over-limit cap polygons after seam synchronization."""
import argparse
from pathlib import Path

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.TopoDS import TopoDS

import _r196_trim_grid as grid
from _r220_boundary_strips import boundary_incidence
from _r228_peak_loops import reorder
from _r230_root_strips import export_and_compare, load_prior
from _r251_native_long_rail import monotone_rail
from _r259_opposite_cap_stations import check_shared_cap_edge


def experiment(prior, output, *, round_number=263, key=70, faces=(23,26)):
    xyz, rows, owners = load_prior(prior)
    before = [xyz[r] for r in rows]
    targets = []
    result = reorder(xyz,rows,owners,prior=prior,targets=targets)
    assert targets and all(f in faces for f,i in targets)
    for old,new in zip(rows,result,strict=True):
        start = old.index(new[0])
        np.testing.assert_array_equal(new, old[start:]+old[:start])
    curve = BRepAdaptor_Curve(TopoDS.Edge_s(grid.edges.FindKey(key)))
    group = [r for r,o in zip(result,owners,strict=True) if o+1==faces[0]]
    chain,_,_ = monotone_rail(xyz,group,key,curve)
    expected = {key: (set(faces), xyz[chain])}
    print("Over-limit polygons checked:", targets)
    export_and_compare(output,prior,round_number,xyz,result,owners,before,owners,expected,
                       score_faces=(26,23,28,27,24,25),patch_faces=faces,error_face=faces[1])
    path = output / f"hull4-r{round_number}-ngons.fbx"
    assert check_shared_cap_edge(prior) == check_shared_cap_edge(path)
    for f in range(1,len(grid.faces)+1):
        assert boundary_incidence(prior,owners,f) == boundary_incidence(path,owners,f)
    print("Boundary incidence identical on all 31 faces")


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("prior",type=Path)
    args=parser.parse_args()
    experiment(args.prior,args.output)
