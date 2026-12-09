"""Put the existing joined tip controls on their native CAD curve without changing connectivity."""
import argparse
from pathlib import Path

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.TopoDS import TopoDS

import _r196_trim_grid as grid
from _r220_boundary_strips import boundary_incidence
from _r230_root_strips import export_and_compare,load_prior
from _r251_native_long_rail import monotone_rail


def run(prior,output):
    xyz,rows,owners=load_prior(prior)
    key=98
    curve=BRepAdaptor_Curve(TopoDS.Edge_s(grid.edges.FindKey(key)))
    chains=[]
    for face in (26,28):
        patch=[r for r,o in zip(rows,owners,strict=True) if o+1==face]
        chain,ts,error=monotone_rail(xyz,patch,key,curve)
        chains.append(chain)
        print(f"Face {face}: {len(chain)-1} segments, maximum native curve residual {error:.6f} mm")
    np.testing.assert_array_equal(*chains)
    points=xyz.copy()
    ids=chain[1:-1]
    assert all(not set(ids).intersection(r) for r,o in zip(rows,owners) if o+1 not in (26,28))
    points[ids]=[curve.Value(t).Coord() for t in ts[1:-1]]
    displacement=np.linalg.norm(points[ids]-xyz[ids],axis=1)
    print(f"{np.count_nonzero(displacement>1e-7)} old controls moved; maximum {max(displacement):.6f} mm; 0 new rim points")
    export_and_compare(output,prior,287,points,rows,owners,[xyz[r] for r in rows],owners,{key:({26,28},points[chain])},
                       score_faces=(26,28,23,27,24,25),patch_faces=(26,28),error_face=26)
    current=output/'hull4-r287-ngons.fbx'
    for f in range(1,len(grid.faces)+1):
        assert boundary_incidence(prior,owners,f)==boundary_incidence(current,owners,f)
    print("Identical boundary incidence on all 31 faces")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("prior",type=Path)
    args=parser.parse_args()
    run(args.prior,args.output)
