"""Dissolve oblique diagonals in the strip triangulation of a trimmed CAD band."""
import argparse
from pathlib import Path

import numpy as np
from shapely.geometry import Polygon
from shapely import union_all

import _r196_trim_grid as grid
from _r220_boundary_strips import boundary, boundary_incidence, edge_uses
from _r230_root_strips import export_and_compare, load_prior


def merge_band(points, source, face):
    surface, bounds, *_ = grid.faces[face-1]
    indices = np.unique(np.concatenate(source))
    coords, = grid.C._surface_uv(surface,bounds,[points[indices]])
    norm = (np.asarray(coords)-bounds[::2]) / (np.asarray(bounds[1::2])-bounds[::2])
    uv = dict(zip(indices,norm,strict=True))
    # Measure regular spacing on each long side independently, away from the tip.
    steps = []
    for side in (0,1):
        stations = np.sort(norm[abs(norm[:,1]-side)<1e-4,0])
        widths = np.diff(stations)
        steps.extend(widths[widths>1e-6])
    spacing = np.median(steps)
    uses = edge_uses(source)
    def oblique(a,b):
        du,dv = abs(uv[a]-uv[b])
        return dv>.9 and du>spacing/2
    diagonals = [(a,b) for a,b in uses if a<b and (b,a) in uses and oblique(a,b)]
    active = dict(enumerate(source))
    for a,b in sorted(diagonals):
        pair = [i for i,row in active.items() if (a,b) in edge_uses([row]) or (b,a) in edge_uses([row])]
        if len(pair)!=2:
            continue
        left,right = [active[i] for i in pair]
        outline = boundary([left,right])
        if not outline:
            continue
        successor = dict(outline)
        if len(successor)!=len(outline) or set(successor)!=set(successor.values()):
            continue
        begin = left[0]
        if begin not in successor:
            begin=min(successor)
        loop=[begin]
        while successor[loop[-1]] not in loop:
            loop.append(successor[loop[-1]])
        if len(loop)!=len(outline) or successor[loop[-1]]!=begin:
            continue
        shapes = [Polygon([uv[v] for v in ring]) for ring in (left,right,loop)]
        if not all(s.is_valid and s.area>0 for s in shapes):
            continue
        merged=union_all(shapes[:2])
        if merged.symmetric_difference(shapes[2]).area>1e-8 or sum(s.area for s in shapes[:2])-merged.area>1e-8:
            continue
        active[min(pair)] = loop
        del active[max(pair)]
        print(f"Face {face}: dissolved diagonal {a}/{b}, transverse U difference {abs(uv[a][0]-uv[b][0]):.6f}")
    result = list(active.values())
    assert boundary(result)==boundary(source)
    print(f"Median normalized rim spacing {spacing:.6f}; {len(diagonals)} oblique candidates, {len(source)-len(result)} dissolved")
    return result


def run(prior, output, *, face=21, round_number=268):
    xyz, rows, owners = load_prior(prior)
    at = np.flatnonzero(owners==face-1)
    group = [rows[i] for i in at]
    revised = merge_band(xyz,group,face)
    final=[r for r,o in zip(rows,owners,strict=True) if o+1!=face]
    final[at[0]:at[0]]=revised
    labels=np.insert(owners[owners!=face-1],at[0],[face-1]*len(revised))
    print("0 new points, 0 moved points")
    export_and_compare(output,prior,round_number,xyz,final,labels,[xyz[r] for r in rows],owners,{},
                       score_faces=(face,29 if face==21 else 21,10,5,24,25),patch_faces=(face,),error_face=face)
    current=output/f"hull4-r{round_number}-ngons.fbx"
    for f in range(1,len(grid.faces)+1):
        assert boundary_incidence(prior,owners,f)==boundary_incidence(current,labels,f), f
    print("Verified original boundary incidence on all 31 faces")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("prior",type=Path)
    args=parser.parse_args()
    run(args.prior,args.output)
