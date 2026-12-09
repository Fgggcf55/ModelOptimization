"""Let the recipient's thirteen band polygons use the adjoining face's exact rail."""
import argparse
from pathlib import Path

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.TopoDS import TopoDS
from shapely.geometry import Polygon
from shapely import union_all

import _r196_trim_grid as grid
from _r220_boundary_strips import boundary_incidence, edge_uses
from _r230_root_strips import export_and_compare, load_prior
from _r242_native_rail import terminal_run
from _r299_follow_adjacent_band_wires import fit_chain


def terminals(rows,chain):
    rail=set(chain)
    uses=edge_uses(rows)
    active={a for a,b in uses if a in rail and b not in rail and (b,a) in uses}
    return [k for k in chain if k in active or k in (chain[0],chain[-1])]


def run(prior,output,round_number=301):
    xyz,rows,owners=load_prior(prior)
    key,face,neighbor=13,4,8
    curve=BRepAdaptor_Curve(TopoDS.Edge_s(grid.edges.FindKey(key)))
    groups=[[r for r,o in zip(rows,owners) if o+1==f] for f in (face,neighbor)]
    old,joined=[fit_chain(xyz,g,key,curve,retain_end_controls=True) for g in groups]
    assert old[0]==joined[0] and old[-1]==joined[-1]
    source=terminals(groups[0],old)
    destination=terminals(groups[1],joined)
    anchors=dict(zip(source,destination,strict=True))
    positions={v:i for i,v in enumerate(joined)}
    result=list(rows)
    before_set=set(old)
    for i in np.flatnonzero(owners==face-1):
        run,rest=terminal_run(rows[i],before_set)
        first,last=anchors[run[0]],anchors[run[-1]]
        a,b=positions[first],positions[last]
        replacement=joined[a:b+1] if a<=b else joined[b:a+1][::-1]
        result[i]=replacement+rest
        assert len(set(result[i]))==len(result[i])
    uv=grid.C._surface_uv(*grid.faces[face-1][:2],[xyz[r] for r,o in zip(result,owners) if o+1==face])
    patches=[Polygon(p) for p in uv]
    assert all(p.is_valid and p.area>0 for p in patches)
    assert abs(sum(p.area for p in patches)-union_all(patches).area)<1e-8
    print(f'Face {face}: {len(old)-1} unjoined rim segments replaced by {len(joined)-1} neighbor segments; '
          f'{len(source)-2} inner terminals, max connection shift {np.linalg.norm(xyz[source]-xyz[destination],axis=1).max():.5f} mm. Zero new or moved control points.')
    export_and_compare(output,prior,round_number,xyz,result,owners,[xyz[r] for r in rows],owners,
                       {key:({face,neighbor},xyz[joined])},score_faces=(4,8,10,3,6,1,5,7),patch_faces=(4,8),error_face=4)
    path=output/f'hull4-r{round_number}-ngons.fbx'
    for f in range(1,len(grid.faces)+1):
        previous=boundary_incidence(prior,owners,f)
        current=boundary_incidence(path,owners,f)
        if f not in (face,neighbor):
            assert previous==current,f
        else:
            assert all(v==(1,0) for v in current.values()),f
    print('Verified all 31 boundary incidences')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('prior',type=Path)
    args=parser.parse_args()
    run(args.prior,args.output)
