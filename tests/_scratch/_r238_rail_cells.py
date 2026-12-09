"""Dissolve zero-width face-9 cells on the synchronized native edge 14."""
import argparse
from pathlib import Path

import numpy as np
from OCP.TopoDS import TopoDS
from shapely import make_valid, union_all
from shapely.geometry import Polygon

import _r196_trim_grid as grid
from _r201_seams import verify
from _r220_boundary_strips import boundary, boundary_incidence
from _r221_sync_curve import CurveSync, curve_chain
from _r230_root_strips import export_and_compare, load_prior


def follow_rail(row, index, chain):
    inside = [v in index for v in row]
    if all(inside):
        return []
    if sum(inside) < 2:
        return row
    start, = [i for i,hit in enumerate(inside) if hit and not inside[i-1]]
    rotated = row[start:] + row[:start]
    end = next(i for i,v in enumerate(rotated) if v not in index)
    a,b = index[rotated[0]], index[rotated[end-1]]
    replacement = chain[min(a,b):max(a,b)+1]
    if a > b:
        replacement = replacement[::-1]
    updated = replacement + rotated[end:]
    first = next(v for v in row if v in updated)
    at = updated.index(first)
    assert len(set(updated)) == len(updated)
    return updated[at:] + updated[:at]


def run(prior, output):
    xyz, rows, owners = load_prior(prior)
    old = [r for r,o in zip(rows,owners,strict=True) if o==8]
    edge = TopoDS.Edge_s(grid.edges.FindKey(14))
    chain, *_ = curve_chain(xyz,old,edge)
    index = {v:i for i,v in enumerate(chain)}
    after, updated = [], []
    for row, owner in zip(rows,owners,strict=True):
        new = follow_rail(row,index,chain) if owner==8 else row
        if new:
            after.append(new)
            updated.append(owner)
    updated = np.asarray(updated)
    new = [r for r,o in zip(after,updated,strict=True) if o==8]
    assert len(new) < len(old) and boundary(new) == boundary(old)
    footprint = []
    for rings in (old,new):
        uv = grid.C._surface_uv(*grid.faces[8][:2],[xyz[r] for r in rings])
        patches = [Polygon(p) for p in uv]
        invalid = sum(not p.is_valid for p in patches)
        print(f"Face 9: {len(rings)} polygons, {invalid} invalid")
        footprint.append(union_all([make_valid(p) for p in patches]))
    assert invalid == 0
    print("Local footprint symmetric difference in native UV", footprint[0].symmetric_difference(footprint[1]).area)
    expected={14:(CurveSync(14).faces,xyz[chain])}
    verify(after,xyz,updated,expected)
    export_and_compare(output,prior,238,xyz,after,updated,[xyz[r] for r in rows],owners,expected,
                       score_faces=(9,5,7,1,10),patch_faces=(5,9),error_face=9)
    path=output / "hull4-r238-ngons.fbx"
    for f in (1,4,5,7,9,10,24,25):
        assert boundary_incidence(prior,owners,f)==boundary_incidence(path,updated,f)


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("prior",type=Path)
    args=parser.parse_args()
    run(args.prior,args.output)
