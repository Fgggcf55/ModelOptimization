"""Remove face-5 flaps folded onto the wrong side of a native trim rail."""
import argparse
from collections import Counter
from pathlib import Path

import numpy as np
from OCP.TopoDS import TopoDS
from shapely import union_all
from shapely.geometry import Polygon

import _r196_trim_grid as grid
from _r201_seams import verify
from _r220_boundary_strips import boundary_incidence, edge_uses
from _r221_sync_curve import CurveSync, curve_chain
from _r230_root_strips import export_and_compare, load_prior
from _r234_trim_cap import trim_domain


def remove_exterior(points, rows, owners, face):
    chosen = np.flatnonzero(owners == face-1)
    rings = [rows[i] for i in chosen]
    surface, bounds, _, loops, _ = grid.faces[face-1]
    domain = trim_domain(surface, bounds, loops[0])
    patches = [Polygon(uv) for uv in grid.C._surface_uv(surface,bounds,[points[r] for r in rings])]
    uses = edge_uses(rings)
    drop = []
    for i, (ring, patch) in enumerate(zip(rings, patches, strict=True)):
        if len(ring) != 3:
            continue
        edges = list(zip(ring, np.roll(ring,-1)))
        folded = sum(uses[e] == 2 and uses[e[::-1]] == 0 for e in edges)
        free = sum(uses[e] == 1 and uses[e[::-1]] == 0 for e in edges)
        if folded == 1 and free == 2 and patch.intersection(domain).area < .001 * patch.area:
            drop.append(i)
    assert drop
    retained = [patch for i,patch in enumerate(patches) if i not in drop]
    before, after = union_all(patches), union_all(retained)
    lost = before.intersection(domain).difference(after).area / domain.area
    assert lost < 1e-9
    print(f"Face {face}: {len(drop)} exterior flaps, trimmed area lost {lost:.10g}; "
          f"largest inside fraction {max(patches[i].intersection(domain).area/patches[i].area for i in drop):.9f}")
    keep = np.ones(len(rows), dtype=bool)
    keep[chosen[drop]] = False
    return [r for r,k in zip(rows,keep,strict=True) if k], owners[keep]


def run(prior, output):
    points, rows, owners = load_prior(prior)
    after, updated = remove_exterior(points, rows, owners, 5)
    chain, *_ = curve_chain(points, [r for r,o in zip(after, updated, strict=True) if o == 6],
                            TopoDS.Edge_s(grid.edges.FindKey(16)))
    expected = {16:(CurveSync(16).faces, points[chain])}
    verify(after, points, updated, expected)
    for rings, own in ((rows,owners),(after,updated)):
        uses = edge_uses(r for r,o in zip(rings,own,strict=True) if o==4)
        print("Same-directed interior edges on face 5:", sum(n==2 and not uses[b,a] for (a,b),n in uses.items()))
    export_and_compare(output,prior,236,points,after,updated,[points[r] for r in rows],owners,expected,
                       score_faces=(5,9,7,1,10), patch_faces=(5,), error_face=5)
    path = output / "hull4-r236-ngons.fbx"
    for f in (1,4,7,9,10,24,25):
        assert boundary_incidence(prior,owners,f) == boundary_incidence(path,updated,f)
    old, new = boundary_incidence(prior,owners,5), boundary_incidence(path,updated,5)
    assert {edge for edge,inc in old.items() if inc==(1,0)} <= {edge for edge,inc in new.items() if inc==(1,0)}
    print("Face 5 exterior incidence before/after:", Counter(old.values()), Counter(new.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("prior", type=Path)
    args = parser.parse_args()
    run(args.prior, args.output)
