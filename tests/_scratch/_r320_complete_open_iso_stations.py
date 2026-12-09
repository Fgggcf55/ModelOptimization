"""Finish skewed trim-band dividers at their CAD root station while retaining open-rim anchors."""
import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np
from shapely.geometry import Polygon

import _r196_trim_grid as grid
from _r220_boundary_strips import boundary, boundary_incidence
from _r230_root_strips import export_and_compare, load_prior
from _r231_insert_stations import split_outer_loop
from _r298_rectangular_cad_grid import expand
from _r307_trimmed_band_arc_roots import arc_tree
from _r312_prune_native_row_siblings import outline
from _r313_split_angular_columns import endpoint


def plan(points,rows,owners,face,splits):
    surface,bounds,*_ = grid.faces[face-1]
    stations=arc_tree(surface,bounds)
    ids=np.flatnonzero(owners==face-1)
    rings=grid.C._surface_uv(surface,bounds,[[points[v] for v in rows[i]] for i in ids])
    coords={v:q for i,ring in zip(ids,rings) for v,q in zip(rows[i],ring)}
    incident=defaultdict(list)
    for i in ids:
        for a,b in zip(rows[i],np.roll(rows[i],-1)):
            incident[tuple(sorted((a,b)))].append(i)
    candidates={}
    for (a,b),pair in incident.items():
        if len(pair)!=2:
            continue
        left,right=coords[a],coords[b]
        if abs(left[1]-right[1])<.9*(bounds[3]-bounds[2]) or abs(left[0]-right[0])<1e-5:
            continue
        nearest=[int(np.argmin(abs(stations-q[0]))) for q in (left,right)]
        if nearest[0]!=nearest[1]:
            continue
        target=stations[nearest[0]]
        # The unaffected end must already be on this independently computed CAD station.
        if min(abs(left[0]-target),abs(right[0]-target))>1e-6:
            continue
        i,j=pair
        parent=outline(rows[i],rows[j])
        ring=np.array([coords[v] for v in parent])
        chord=tuple(endpoint(points,parent,ring,target,v,surface,splits) for v in bounds[2:])
        candidates[i,j]=chord
        print(f'Face {face}: realign skewed U {left[0]:.7f}/{right[0]:.7f} to {target:.7f}')
    assert candidates
    return candidates


def run(prior,output,round_number=320):
    xyz,rows,owners=load_prior(prior)
    points=list(xyz)
    splits,plans={},{}
    for face in (21,29):
        plans.update(plan(points,rows,owners,face,splits))
    inserts={k:[i] for (a,b),i in splits.items() for k in ((a,b),(b,a))}
    new=expand(rows,inserts)
    for (i,j),chord in plans.items():
        loop=outline(new[i],new[j])
        new[i],new[j]=split_outer_loop([loop],[chord])
    points=np.asarray(points)
    for face in (21,29):
        group=[r for r,o in zip(new,owners) if o+1==face]
        patches=[Polygon(q) for q in grid.C._surface_uv(*grid.faces[face-1][:2],[points[r] for r in group])]
        assert all(p.is_valid and p.area>0 for p in patches)
        old=[r for r,o in zip(rows,owners) if o+1==face]
        count=sum(tuple(sorted(k)) in splits for k in boundary(old))
        print(f'Face {face}: {count} new open boundary points, unchanged polygon count')
    export_and_compare(output,prior,round_number,points,new,owners,[xyz[r] for r in rows],owners,{},
                       score_faces=(21,29,24,25,10,1,5,7),patch_faces=(21,29),error_face=29)
    path=output/f'hull4-r{round_number}-ngons.fbx'
    for f in range(1,len(grid.faces)+1):
        old=boundary_incidence(prior,owners,f)
        actual=boundary_incidence(path,owners,f)
        if old is None:
            assert actual is None
            continue
        expected={}
        for (a,b),state in old.items():
            chain=[a,*inserts.get((a,b),()),b]
            expected.update(dict.fromkeys(zip(chain,chain[1:]),state))
        assert actual==expected,f
    print('All original shared edge incidences and controls preserved')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('prior',type=Path)
    args=parser.parse_args()
    run(args.prior,args.output)
