"""Thread the near-rail controls of face 1 in their actual native curve order."""
import argparse
from pathlib import Path

import numpy as np
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.TopoDS import TopoDS
from shapely import union_all
from shapely.geometry import Polygon

import _r196_trim_grid as grid
from _r220_boundary_strips import boundary_incidence, edge_uses
from _r221_sync_curve import CurveSync, curve_chain
from _r230_root_strips import export_and_compare, load_prior
from _r234_trim_cap import trim_domain
from _r237_sync_rail14 import project
from _r238_rail_cells import follow_rail


def curve_stations(key, xyz):
    edge = TopoDS.Edge_s(grid.edges.FindKey(key))
    curve = BRep_Tool.Curve_s(edge,0.,0.)
    adaptor = BRepAdaptor_Curve(edge)
    lo,hi = adaptor.FirstParameter(),adaptor.LastParameter()
    ts = np.array([project(curve,lo,hi,point) for point in xyz])
    gap = np.linalg.norm(xyz-np.array([curve.Value(t).Coord() for t in ts]),axis=1)
    return ts,gap


def run(prior, output):
    xyz,rows,owners = load_prior(prior)
    old = [r for r,o in zip(rows,owners,strict=True) if o==0]
    ids = np.unique(np.concatenate(old))
    ts,near = curve_stations(3,xyz[ids])
    _,opposite = curve_stations(1,xyz[ids])
    selected = np.flatnonzero(near<opposite)
    order = selected[np.argsort(ts[selected])]
    assert np.all(np.diff(ts[order])>1e-9)
    assert max(near[order[1:-1]]) < min(opposite[order[1:-1]])*.001
    chain = ids[order].tolist()
    print(f"Native edge 3: {len(chain)} existing controls, max interior distance {near[order[1:-1]].max():.6f} mm, "
          f"end gaps {near[order[[0,-1]]].round(6)} mm")
    index = {v:i for i,v in enumerate(chain)}
    after,updated = [],[]
    for row,owner in zip(rows,owners,strict=True):
        new = follow_rail(row,index,chain) if owner==0 else row
        if new:
            after.append(new)
            updated.append(owner)
    updated = np.asarray(updated)
    new = [r for r,o in zip(after,updated,strict=True) if o==0]
    np.testing.assert_array_equal(np.unique(np.concatenate(new)),ids)
    surface,bounds,_,loops,_=grid.faces[0]
    domain=trim_domain(surface,bounds,loops[0])
    footprint=[]
    for group in (old,new):
        uses=edge_uses(group)
        misoriented=sum(n==2 and not uses[b,a] for (a,b),n in uses.items())
        patches=[Polygon(uv) for uv in grid.C._surface_uv(surface,bounds,[xyz[r] for r in group])]
        assert all(p.is_valid for p in patches)
        footprint.append(union_all(patches))
        print(f"Face 1: {len(group)} polygons, {misoriented} same-winding interior edges")
    assert misoriented==0
    loss=footprint[0].intersection(domain).difference(footprint[1]).area/domain.area
    print("Fraction of former trimmed coverage lost:",loss)
    assert loss<1e-6
    use=edge_uses(new)
    assert all(use[a,b]+use[b,a]==1 for a,b in zip(chain,chain[1:]))
    other, *_ = curve_chain(xyz,new,TopoDS.Edge_s(grid.edges.FindKey(1)))
    expected={1:(CurveSync(1).faces,xyz[other])}
    export_and_compare(output,prior,241,xyz,after,updated,[xyz[r] for r in rows],owners,expected,
                       score_faces=(1,9,5,7,10),patch_faces=(1,9),error_face=1)
    path=output/"hull4-r241-ngons.fbx"
    for f in (5,7,9,10,24,25):
        assert boundary_incidence(prior,owners,f)==boundary_incidence(path,updated,f)
    old,new=boundary_incidence(prior,owners,1),boundary_incidence(path,updated,1)
    assert {e for e,k in old.items() if k==(1,0)} <= {e for e,k in new.items() if k==(1,0)}


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("prior",type=Path)
    args=parser.parse_args()
    run(args.prior,args.output)
