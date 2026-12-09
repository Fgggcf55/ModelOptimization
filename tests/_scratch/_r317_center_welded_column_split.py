"""Move a surviving off-center column divider onto its native midpoint, retaining welded rail anchors."""
import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np
from shapely.geometry import Polygon

import _r196_trim_grid as grid
from _r220_boundary_strips import boundary_incidence
from _r230_root_strips import export_and_compare, load_prior
from _r231_insert_stations import split_outer_loop
from _r298_rectangular_cad_grid import expand
from _r310_local_row_parameters import row_layout
from _r312_prune_native_row_siblings import outline
from _r313_split_angular_columns import endpoint


def plan(points, rows, owners, face, splits):
    surface, bounds, *_ = grid.faces[face - 1]
    _, (roots, _) = row_layout(surface, bounds)
    ids = np.flatnonzero(owners == face - 1)
    rings = grid.C._surface_uv(surface, bounds, [[points[v] for v in rows[i]] for i in ids])
    uv = {v: p for i, ring in zip(ids, rings) for v, p in zip(rows[i], ring)}
    boxes = {i: np.asarray(Polygon(r).bounds) for i,r in zip(ids,rings)}
    incident = defaultdict(list)
    for i in ids:
        row = rows[i]
        for a,b in zip(row, np.roll(row,-1)):
            incident[tuple(sorted((a,b)))].append(i)
    selected = {}
    for (a,b), pair in incident.items():
        if len(pair) != 2 or abs(uv[a][0] - uv[b][0]) > 1e-6:
            continue
        i,j = pair
        left,right = boxes[i],boxes[j]
        if max(abs(left[[1,3]]-right[[1,3]])) > 1e-6:
            continue
        lo, hi = min(left[0], right[0]), max(left[2], right[2])
        l,h = (int(np.argmin(abs(roots-x))) for x in (lo,hi))
        if h != l+1 or h == len(roots)-1 or max(abs(roots[l]-lo),abs(roots[h]-hi)) > 1e-5:
            continue
        center = (roots[l]+roots[h])*.5
        if abs(uv[a][0]-center) <= 1e-5:
            continue
        shell = outline(rows[i],rows[j])
        ring = np.array([uv[v] for v in shell])
        v,t = left[[1,3]]
        if abs(Polygon(ring).area / ((hi-lo)*(t-v))-1) > 1e-4:
            continue
        chord = tuple(endpoint(points,shell,ring,center,y,surface,splits) for y in (v,t))
        selected[i,j] = chord
        print(f'Face {face}: primary span {l}, U {uv[a][0]:.7f} -> {center:.7f}; unchanged parent and root count')
    assert selected
    return selected


def run(prior,output,round_number=317):
    xyz,rows,owners=load_prior(prior)
    points=list(xyz)
    splits,plans={},{}
    for face in (24,25):
        plans.update(plan(points,rows,owners,face,splits))
    inserts={k:[i] for (a,b),i in splits.items() for k in ((a,b),(b,a))}
    new=expand(rows,inserts)
    for (i,j),chord in plans.items():
        shell=outline(new[i],new[j])
        new[i],new[j]=split_outer_loop([shell],[chord])
    points=np.asarray(points)
    for f in (24,25):
        group=[r for r,o in zip(new,owners) if o+1==f]
        patches=[Polygon(q) for q in grid.C._surface_uv(*grid.faces[f-1][:2],[points[r] for r in group])]
        assert all(p.is_valid and p.area>0 for p in patches)
    print(f'{len(points)-len(xyz)} new control points; all original coordinates and polygon counts preserved')
    export_and_compare(output,prior,round_number,points,new,owners,[xyz[r] for r in rows],owners,{},
                       score_faces=(24,25,23,27,10,1,5,7),patch_faces=(23,24,25,27),error_face=24)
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
    print('Verified all 31 boundary incidences and every shared new segment')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('prior',type=Path)
    args=parser.parse_args()
    run(args.prior,args.output)
