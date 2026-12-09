"""Trace a displaced trim rail and synchronize the opposite native CAD chains."""
import argparse
from pathlib import Path
import numpy as np
from OCP.TopoDS import TopoDS
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.GeomAPI import GeomAPI_ProjectPointOnCurve
from OCP.gp import gp_Pnt
from _r220_boundary_strips import boundary
from _r230_root_strips import load_prior
from _r220_boundary_strips import boundary_incidence
from _r221_sync_curve import CurveSync, curve_chain
from _r230_root_strips import export_and_compare
import _r196_trim_grid as grid

def project(curve, lo, hi, point):
    project = GeomAPI_ProjectPointOnCurve(gp_Pnt(*point),curve,lo,hi)
    candidates = [lo,hi]
    if project.NbPoints():
        candidates.append(project.LowerDistanceParameter())
    return min(candidates,key=lambda t: np.linalg.norm(point - curve.Value(t).Coord()))


def trace(points, rows, edge):
    outer = boundary(rows)
    successor = dict(outer)
    assert len(successor)==len(outer) and set(successor)==set(successor.values())
    ids = np.array(sorted(successor))
    adaptor = BRepAdaptor_Curve(edge)
    lo,hi = adaptor.FirstParameter(),adaptor.LastParameter()
    curve=BRep_Tool.Curve_s(edge,0.,0.)
    ends = [ids[np.argmin(np.linalg.norm(points[ids]-adaptor.Value(t).Coord(),axis=1))] for t in (lo,hi)]
    candidates=[]
    for a,b in (ends,ends[::-1]):
        chain=[a]
        while chain[-1] != b:
            nxt = successor[chain[-1]]
            assert nxt not in chain
            chain.append(nxt)
        if a!=ends[0]:
            chain.reverse()
        ts=np.array([project(curve,lo,hi,points[i]) for i in chain])
        ts[[0,-1]]=[lo,hi]
        distances=np.linalg.norm(points[chain]-np.array([adaptor.Value(t).Coord() for t in ts]),axis=1)
        candidates.append((distances.max(),chain,ts,distances))
    candidates.sort(key=lambda item:item[0])
    residual,chain,ts,dist = candidates[0]
    print('trace length',len(chain),'max displacement',residual,'other path',candidates[1][0],'end gaps',dist[[0,-1]],'min chord',np.linalg.norm(np.diff(points[chain],axis=0),axis=1).min())
    assert np.all(np.diff(ts)>0)
    assert residual < .5 * candidates[1][0]
    assert residual < np.linalg.norm(np.diff(points[chain],axis=0),axis=1).min()
    return chain,ts,dist

def run(prior, output):
    points, rows, owners = load_prior(prior)
    original = points.copy()
    edge = TopoDS.Edge_s(grid.edges.FindKey(14))
    group = [row for row,owner in zip(rows,owners,strict=True) if owner == 4]
    chain, ts, distances = trace(points, group, edge)
    curve = BRepAdaptor_Curve(edge)
    interior = chain[1:-1]
    assert all(not set(row).intersection(interior) for row,owner in zip(rows,owners,strict=True) if owner != 4)
    points[interior] = [curve.Value(t).Coord() for t in ts[1:-1]]
    print(f"Projected {len(interior)} face 5 boundary points, max {max(distances[1:-1]):.6f} mm")
    sync = CurveSync(14)
    after, updated = sync(points, rows, owners)
    np.testing.assert_array_equal(updated, owners)
    changed = sorted({int(owner)+1 for a,b,owner in zip(rows, after, owners, strict=True)
                      if not np.array_equal(a,b) or not np.array_equal(original[a],points[b])})
    print("Changed CAD faces:",changed)
    rail, *_ = curve_chain(points, [r for r,o in zip(after,owners,strict=True) if o==6],
                           TopoDS.Edge_s(grid.edges.FindKey(16)))
    sync.expected[16] = CurveSync(16).faces, points[rail]
    export_and_compare(output, prior, 237, points, after, owners, [original[row] for row in rows], owners, sync.expected,
                       score_faces=tuple(dict.fromkeys([5,9,7,1,10,*changed])), patch_faces=changed, error_face=5)
    path = output / "hull4-r237-ngons.fbx"
    for face in (1,7,24,25):
        assert boundary_incidence(prior,owners,face) == boundary_incidence(path,owners,face)
    for face in (4,5,9,10):
        for source in (prior,path):
            incidence = boundary_incidence(source,owners,face)
            print(source.stem,face,len(incidence),"boundary segments,",sum(n==(1,0) for n in incidence.values()),"oppositely paired")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("prior",type=Path)
    args=parser.parse_args()
    run(args.prior,args.output)
