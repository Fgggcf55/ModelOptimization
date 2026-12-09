"""Reuse one existing FBX control at the CAD vertex common to edges 19 and 5."""
import argparse
from collections import Counter
from pathlib import Path

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.TopoDS import TopoDS

import _r196_trim_grid as grid
from _r220_boundary_strips import boundary_incidence
from _r221_sync_curve import CurveSync, curve_chain
from _r230_root_strips import export_and_compare, load_prior


def run(prior, output):
    points, rows, owners = load_prior(prior)
    edge = TopoDS.Edge_s(grid.edges.FindKey(19))
    curve = BRepAdaptor_Curve(edge)
    corner = np.asarray(curve.Value(curve.LastParameter()).Coord())
    incident = set()
    for face, (_, _, _, loops, _) in enumerate(grid.faces, 1):
        for key, _ in loops[0]:
            native = BRepAdaptor_Curve(TopoDS.Edge_s(grid.edges.FindKey(key)))
            if any(np.linalg.norm(corner - native.Value(t).Coord()) < .001 for t in
                   (native.FirstParameter(), native.LastParameter())):
                incident.add(face)
                break
    candidates = Counter()
    for f in sorted(incident):
        ids = np.unique(np.concatenate([r for r, o in zip(rows, owners, strict=True) if o+1 == f]))
        distance = np.linalg.norm(points[ids] - corner, axis=1)
        nearest, second = np.argsort(distance)[:2]
        assert distance[nearest] < .1 * distance[second]
        candidates[int(ids[nearest])] += 1
    # Prefer a native control already shared by several of the incident patches.
    target = min(candidates, key=lambda i: (-candidates[i], np.linalg.norm(points[i]-corner), i))
    assert np.linalg.norm(points[target]-corner) < .001
    mapping = dict.fromkeys(candidates, target)
    after = [[mapping.get(v, v) for v in r] for r in rows]
    assert all(len(r) == len(set(r)) for r in after)
    changed = sorted({int(o)+1 for a,b,o in zip(rows, after, owners, strict=True) if a != b})
    assert set(changed) <= incident
    print(f"Native corner: incident faces {sorted(incident)}, controls {dict(candidates)}, target {target}, "
          f"changed faces {changed}, max movement {max(np.linalg.norm(points[v]-points[target]) for v in candidates):.6f} mm")
    expected = {}
    for key in (19, 10, 1, 3, 14, 16):
        sides = CurveSync(key).faces
        selected = [r for r, o in zip(after, owners, strict=True) if o+1 == min(sides)]
        chain, *_ = curve_chain(points, selected, TopoDS.Edge_s(grid.edges.FindKey(key)))
        expected[key] = sides, points[chain]
    export_and_compare(output, prior, 250, points, after, owners, [points[r] for r in rows], owners, expected,
                       score_faces=(8, 2, 7, 1, 10), patch_faces=sorted(incident), error_face=8)
    path = output / "hull4-r250-ngons.fbx"
    for f in range(1, len(grid.faces)+1):
        before = boundary_incidence(prior, owners, f)
        actual = boundary_incidence(path, owners, f)
        if before is None:
            assert actual is None
            continue
        mapped = {(mapping.get(a,a), mapping.get(b,b)): n for (a,b),n in before.items()}
        assert len(mapped) == len(before) and mapped.keys() == actual.keys()
        assert all(actual[k] == (1,0) for k,n in mapped.items() if n == (1,0))
        if f in incident:
            print(f"Face {f} paired rim segments: {sum(n == (1,0) for n in before.values())} -> "
                  f"{sum(n == (1,0) for n in actual.values())} of {len(actual)}")
        else:
            assert actual == before


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("prior", type=Path)
    args = parser.parse_args()
    run(args.prior, args.output)
