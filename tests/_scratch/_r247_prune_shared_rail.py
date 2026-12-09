"""Remove CAD rail samples only if both patches preserve all interior wires and chord tolerance."""
import argparse
from functools import lru_cache
from pathlib import Path

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.TopoDS import TopoDS

import _r196_trim_grid as grid
from _r201_seams import verify
from _r220_boundary_strips import boundary_incidence, edge_uses
from _r221_sync_curve import CurveSync, curve_chain
from _r230_root_strips import export_and_compare, load_prior


def rail_simplification(points, rows, owners, key):
    edge = TopoDS.Edge_s(grid.edges.FindKey(key))
    sides = CurveSync(key).faces
    source_face = min(sides)
    face_rows = [r for r, o in zip(rows, owners, strict=True) if o + 1 == source_face]
    chain, parameters, *_ = curve_chain(points, face_rows, edge)
    verify(rows, points, owners, {key: (sides, points[chain])})
    neighbors = {v: set() for v in chain[1:-1]}
    protected = {chain[0], chain[-1]}
    for row, owner in zip(rows, owners, strict=True):
        for i, vertex in enumerate(row):
            if vertex in neighbors:
                neighbors[vertex].update((row[i-1], row[(i+1) % len(row)]))
                if owner + 1 not in sides:
                    protected.add(vertex)
    for i, vertex in enumerate(chain[1:-1], 1):
        if neighbors[vertex] != {chain[i-1], chain[i+1]}:
            protected.add(vertex)
    curve = BRepAdaptor_Curve(edge)
    low, high = curve.FirstParameter(), curve.LastParameter()
    ts = [low + parameters[v] * (high - low) for v in chain]

    @lru_cache(maxsize=None)
    def sag(i, j, samples):
        start, end = points[[chain[i], chain[j]]]
        ab = end - start
        xyz = np.asarray([curve.Value(t).Coord() for t in np.linspace(ts[i], ts[j], samples)])
        offset = xyz - start
        factor = np.clip((offset @ ab) / (ab @ ab), 0., 1.)
        return float(np.linalg.norm(offset - factor[:, None] * ab, axis=1).max())

    def peak(indices, n):
        return max(sag(i, j, n) for i, j in zip(indices, indices[1:]))

    baseline = list(range(len(chain)))
    budget = peak(baseline, 513)
    anchors = [i for i, vertex in enumerate(chain) if vertex in protected]
    keep = [0]
    for first, last in zip(anchors, anchors[1:]):
        # Minimize segment count and then cumulative squared chord error.
        paths = {first: (0, 0., ())}
        for j in range(first + 1, last + 1):
            choices = []
            for i in range(first, j):
                error = sag(i, j, 513)
                if error <= budget + 1e-9:
                    count, cost, path = paths[i]
                    choices.append((count + 1, cost + error**2, (*path, j)))
            paths[j] = min(choices)
        keep.extend(paths[last][2])
    old_peak, new_peak = peak(baseline, 2049), peak(keep, 2049)
    assert new_peak <= old_peak + 1e-6
    kept = [chain[i] for i in keep]
    print(f"Rail {key}: {len(chain)-1} -> {len(kept)-1} segments, {len(anchors)} anchors; "
          f"2049-point chord sag {old_peak:.6f} -> {new_peak:.6f} mm")
    return sides, chain, kept


def run(prior, output, *, key=3, round_number=247):
    points, rows, owners = load_prior(prior)
    sides, chain, kept = rail_simplification(points, rows, owners, key)
    removed = set(chain) - set(kept)
    assert removed
    after = [[v for v in row if v not in removed] for row in rows]
    assert all(len(row) == len(set(row)) >= 3 for row in after)
    for f in sides:
        def inner(mesh):
            uses = edge_uses(r for r, o in zip(mesh, owners, strict=True) if o + 1 == f)
            return {edge: n for edge, n in uses.items() if edge[::-1] in uses}
        assert inner(after) == inner(rows)
    assert all(a == b for a, b, o in zip(after, rows, owners, strict=True) if o+1 not in sides)
    expected = {key: (sides, points[kept])}
    export_and_compare(output, prior, round_number, points, after, owners, [points[r] for r in rows],
                       owners, expected, score_faces=(9, 1, 5, 7, 10), patch_faces=sorted(sides), error_face=9)
    path = output / f"hull4-r{round_number}-ngons.fbx"
    for f in range(1, len(grid.faces) + 1):
        original = boundary_incidence(prior, owners, f)
        updated = boundary_incidence(path, owners, f)
        if f not in sides:
            assert original == updated, f
            continue
        forward = (chain[0], chain[1]) in original
        def segments(ids):
            oriented = ids if forward else ids[::-1]
            return set(zip(oriented, oriented[1:]))
        source, target = segments(chain), segments(kept)
        assert all(original[k] == (1, 0) for k in source)
        assert updated == {**{e: v for e, v in original.items() if e not in source},
                           **dict.fromkeys(target, (1, 0))}
    print("Verified native boundary incidence on all 31 CAD faces")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("prior", type=Path)
    args = parser.parse_args()
    run(args.prior, args.output)
