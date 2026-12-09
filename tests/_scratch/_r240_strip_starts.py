"""Choose cyclic starts for the face 5 strips without moving any editable edge."""
import argparse
from pathlib import Path

import numpy as np
from OCP.TopoDS import TopoDS
from shapely.geometry import Point, Polygon

import _r196_trim_grid as grid
from _r220_boundary_strips import boundary_incidence, edge_uses
from _r220_strip_score import tessellation, sample_distances
from _r221_sync_curve import CurveSync, curve_chain
from _r227_strip_loop import choose_start
from _r228_patch_compare import patch_compare
from _r230_root_strips import export_and_compare, load_prior


def optimize_face(prior, points, rows, owners, triangles, labels, after, face):
    selected = np.flatnonzero(owners == face-1)
    surface, bounds, *_ = grid.faces[face-1]
    old = [rows[i] for i in selected]
    uv = grid.C._surface_uv(surface, bounds, [points[row] for row in old])
    shapes = [Polygon(poly) for poly in uv]
    ticks = (np.arange(21) + .5) / 21
    domain = grid.trim_domain(face)
    probes = [(u,v) for u in bounds[0] + ticks * (bounds[1]-bounds[0])
              for v in bounds[2] + ticks * (bounds[3]-bounds[2]) if domain.covers(Point(u,v))]
    distance = sample_distances(triangles[owners[labels]==face-1], [surface.Value(u,v).Coord() for u,v in probes])
    peak = Point(probes[np.argmax(distance)])
    index, = [i for i,poly in zip(selected, shapes, strict=True) if poly.covers(peak)]
    print(f"Face {face} previous peak {max(distance):.6f} mm at {peak}, polygon {index}")
    for i in selected:
        after[i] = choose_start(face, i, rows[i], points, prior=prior)
    assert edge_uses(old) == edge_uses(after[i] for i in selected)
    print("Changed loop starts:", [int(i) for i in selected if not np.array_equal(rows[i],after[i])])
    return index


def run(prior, output, *, round_number=240, layouts=((5,(14,16)),), score_faces=(5,9,7,1,10)):
    points, rows, owners = load_prior(prior)
    before = [points[row] for row in rows]
    triangles, labels = tessellation(prior, before)
    after = list(rows)
    expected, targets, patch_faces = {}, [], set()
    for face, rails in layouts:
        index = optimize_face(prior,points,rows,owners,triangles,labels,after,face)
        targets.append((face,index))
        group = [r for r,o in zip(rows,owners,strict=True) if o==face-1]
        for key in rails:
            chain, *_ = curve_chain(points, group, TopoDS.Edge_s(grid.edges.FindKey(key)))
            sides = CurveSync(key).faces
            patch_faces.update(sides)
            expected[key] = sides,points[chain]
    export_and_compare(output, prior, round_number, points, after, owners, before, owners, expected,
                       score_faces=score_faces,patch_faces=sorted(patch_faces),error_face=layouts[0][0])
    path = output / f"hull4-r{round_number}-ngons.fbx"
    for f in (1,5,7,9,10,24,25):
        assert boundary_incidence(prior,owners,f) == boundary_incidence(path,owners,f)
    patch_compare(prior,path,owners,targets,output/f"hull4-r{round_number}-peak.png")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("prior",type=Path)
    args=parser.parse_args()
    run(args.prior,args.output)
