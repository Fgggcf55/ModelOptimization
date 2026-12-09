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


def run(prior, output):
    points, rows, owners = load_prior(prior)
    selected = np.flatnonzero(owners == 4)
    surface, bounds, *_ = grid.faces[4]
    before = [points[row] for row in rows]
    old = [rows[i] for i in selected]
    uv = grid.C._surface_uv(surface, bounds, [before[i] for i in selected])
    shapes = [Polygon(poly) for poly in uv]
    triangles, labels = tessellation(prior, before)
    ticks = (np.arange(21) + .5) / 21
    domain = grid.trim_domain(5)
    probes = [(u,v) for u in bounds[0] + ticks * (bounds[1]-bounds[0])
              for v in bounds[2] + ticks * (bounds[3]-bounds[2]) if domain.covers(Point(u,v))]
    distance = sample_distances(triangles[owners[labels]==4], [surface.Value(u,v).Coord() for u,v in probes])
    peak = Point(probes[np.argmax(distance)])
    index, = [i for i,poly in zip(selected, shapes, strict=True) if poly.covers(peak)]
    print(f"Previous peak {max(distance):.6f} mm at {peak}, polygon {index}")
    after = list(rows)
    for i in selected:
        after[i] = choose_start(5, i, rows[i], points, prior=prior)
    assert edge_uses(old) == edge_uses(after[i] for i in selected)
    print("Changed loop starts:", [int(i) for i in selected if not np.array_equal(rows[i],after[i])])
    expected = {}
    for key in (14,16):
        edge = TopoDS.Edge_s(grid.edges.FindKey(key))
        chain, *_ = curve_chain(points, old, edge)
        expected[key] = CurveSync(key).faces,points[chain]
    export_and_compare(output, prior, 240, points, after, owners, before, owners, expected,
                       score_faces=(5,9,7,1,10),patch_faces=(5,7,9),error_face=5)
    path = output / "hull4-r240-ngons.fbx"
    for f in (1,5,7,9,10,24,25):
        assert boundary_incidence(prior,owners,f) == boundary_incidence(path,owners,f)
    patch_compare(prior,path,owners,[(5,index)],output/"hull4-r240-peak.png")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("prior",type=Path)
    args=parser.parse_args()
    run(args.prior,args.output)
