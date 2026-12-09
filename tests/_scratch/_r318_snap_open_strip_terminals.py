"""Place existing strip ends on open native CAD edges at their unchanged longitudinal parameter."""
import argparse
from pathlib import Path

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.TopoDS import TopoDS
from shapely import union_all
from shapely.geometry import Polygon

import _r196_trim_grid as grid
from _r220_boundary_strips import boundary, boundary_incidence, edge_uses
from _r230_root_strips import export_and_compare, load_prior


def snap(xyz, rows, owners, face, rails):
    surface, bounds, *_ = grid.faces[face - 1]
    group = [r for r,o in zip(rows,owners) if o+1==face]
    uses = edge_uses(group)
    connected = [r for r in group if any((b,a) in uses for a,b in edge_uses([r]))]
    isolated = {v for r in group if r not in connected for v in r}
    internal = edge_uses(connected)
    rim = {v for edge in boundary(connected) for v in edge}
    ids = sorted({v for a,b in internal if (b,a) in internal for v in (a,b)} & (rim - isolated))
    uv, = grid.C._surface_uv(surface,bounds,[xyz[ids]])
    other = {v for r,o in zip(rows,owners) if o+1!=face for v in r}
    changes = []
    for key in rails:
        users={i for i,(_,_,_,loops,_) in enumerate(grid.faces,1) if any(k==key for l in loops for k,_ in l)}
        assert users=={face}
        curve=BRepAdaptor_Curve(TopoDS.Edge_s(grid.edges.FindKey(key)))
        first,last=curve.FirstParameter(),curve.LastParameter()
        samples=np.linspace(first,last,17)
        trace,=grid.C._surface_uv(surface,bounds,[[curve.Value(t).Coord() for t in samples]])
        trace=np.asarray(trace)
        sign=np.sign(trace[-1,0]-trace[0,0])
        assert np.all(sign*np.diff(trace[:,0])>0)
        v_edge=trace[:,1].mean()
        assert np.ptp(trace[:,1]) < 1e-5
        for vertex,(u,v) in zip(ids,uv):
            if vertex in other or abs(v-v_edge) > .01*(bounds[3]-bounds[2]):
                continue
            if not min(trace[:,0])+1e-6 < u < max(trace[:,0])-1e-6:
                continue
            lo,hi=first,last
            for _ in range(38):
                t=(lo+hi)*.5
                candidate=curve.Value(t).Coord()
                position,=grid.C._surface_uv(surface,bounds,[[candidate]])
                diff=position[0][0]-u
                if sign*diff<0:lo=t
                else:hi=t
            assert abs(diff)<1e-7
            drift=np.linalg.norm(xyz[vertex]-candidate)
            if drift>1e-5:
                changes.append(drift)
                xyz[vertex]=candidate
    assert changes
    patches = [Polygon(q) for q in grid.C._surface_uv(surface,bounds,[xyz[r] for r in group])]
    assert all(p.is_valid and p.area>0 for p in patches)
    assert abs(sum(p.area for p in patches)/union_all(patches).area-1)<1e-7
    print(f'Face {face}: {len(changes)} open-boundary terminals placed on their native curves; '
          f'maximum displacement {max(changes):.5f} mm; no added vertex, stationary shared edges and sliver')


def run(prior, output, round_number=318):
    xyz,rows,owners=load_prior(prior)
    before=[xyz[r].copy() for r in rows]
    for f,rails in [(21,(63,65)),(29,(103,105))]:
        snap(xyz,rows,owners,f,rails)
    export_and_compare(output,prior,round_number,xyz,rows,owners,before,owners,{},
                       score_faces=(21,29,24,25,10,1,5,7),patch_faces=(21,29),error_face=21)
    path=output/f'hull4-r{round_number}-ngons.fbx'
    for f in range(1,len(grid.faces)+1):
        assert boundary_incidence(prior,owners,f)==boundary_incidence(path,owners,f)
    print('Verified the original indexed boundary incidences of all 31 faces')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('prior',type=Path)
    args=parser.parse_args()
    run(args.prior,args.output)
