"""Intersect a cap's arc-length station targets with its two native CAD rails."""
import argparse
from pathlib import Path

import numpy as np

import _r196_trim_grid as grid
from _r220_boundary_strips import boundary_incidence
from _r230_root_strips import export_and_compare, load_prior
from _r231_insert_stations import insert_rails
from _r256_guarded_cap import guarded_layout
from _r257_cap_stations import span_rows
from _r266_arc_cap_anchors import arc_stations


def run(prior, output, *, face=23, rails=(72,70), round_number=267, station_rule=arc_stations, trace=None):
    xyz, rows, owners = load_prior(prior)
    surface, bounds, *_ = grid.faces[face-1]
    own = [r for r,o in zip(rows,owners,strict=True) if o+1 == face]
    stops = station_rule(surface, bounds, len(own))
    middle = (bounds[2]+bounds[3])/2
    ids = np.unique(np.concatenate(own))
    uv = np.asarray(grid.C._surface_uv(surface,bounds,[xyz[ids]])[0])
    ends = []
    for u in bounds[:2]:
        at_end = abs(uv[:,0]-u)<1e-6
        # A collapsed end has a single spatial control for every V.
        if at_end.sum()==1:
            point, = ids[at_end]
        else:
            point, = ids[at_end & (abs(uv[:,1]-middle)<1e-6)]
        ends.append(point)
    points,chords,inserts,expected = insert_rails(xyz,rows,owners,len(own),face=face,rails=rails,stations=stops,trace=trace)
    expanded = [[v for a,b in zip(row,np.roll(row,-1)) for v in (a,*inserts.get((a,b),()))] for row in rows]
    print(f"{len(points)-len(xyz)} new CAD rail points, {len(stops)} new ridge points")
    points, rebuilt, labels = span_rows(points,expanded,owners,face,chords,stops,*ends)
    result, updated = guarded_layout(prior,points,rebuilt,labels,face,check_rotations=True)
    np.testing.assert_array_equal(points[:len(xyz)],xyz)
    for old,new in zip((r for r,o in zip(rows,owners) if o+1 != face),
                       (r for r,o in zip(result,updated) if o+1 != face),strict=True):
        np.testing.assert_array_equal(old,[v for v in new if v<len(xyz)])
    export_and_compare(output,prior,round_number,points,result,updated,[xyz[r] for r in rows],owners,expected,
                       score_faces=(face, *(f for f in (23,27,26,28,24,25) if f!=face)),patch_faces=(face,),error_face=face)
    path = output/f"hull4-r{round_number}-ngons.fbx"
    for f in range(1,len(grid.faces)+1):
        original = boundary_incidence(prior,owners,f)
        actual = boundary_incidence(path,updated,f)
        if original is None:
            assert actual is None
            continue
        subdivided = {}
        for (a,b),incidence in original.items():
            chain = [a,*inserts.get((a,b),()),b]
            subdivided.update(dict.fromkeys(zip(chain,chain[1:]),incidence))
        assert actual==subdivided, f
    print("Verified all 31 boundary incidences and preserved all other editable interior edges")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("prior",type=Path)
    args = parser.parse_args()
    run(args.prior,args.output)
