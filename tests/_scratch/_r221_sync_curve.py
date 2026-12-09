"""Unify the two FBX boundary chains of a native CAD edge by curve parameter."""
import argparse
from functools import partial
from pathlib import Path

import numpy as np
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.GeomAPI import GeomAPI_ProjectPointOnCurve
from OCP.TopoDS import TopoDS
from OCP.gp import gp_Pnt

from fbx_tools import FBX
from forgebridge.topology import IndexRows
import _r196_trim_grid as grid
from _r200_hull4_compare import read_back
from _r201_seams import verify
from _r208_pole_spacing import pole_weights
from _r212_edge_density import experiment
from _r213_discrete_edge_intervals import intersected_intervals
from _r217_sparse_rail import sparse_rail_rule
from _r218_pole_loop_start import start_at_pole
from _r219_pole_parameters import place_dividers
from _r220_boundary_strips import boundary, boundary_incidence
from _r220_strip_score import compare


def curve_chain(points, face_rows, edge):
    outer = boundary(face_rows)
    assert outer, "Expected a manifold boundary"
    ids = np.unique(list(outer))
    adaptor = BRepAdaptor_Curve(edge)
    lo, hi = adaptor.FirstParameter(), adaptor.LastParameter()
    curve = BRep_Tool.Curve_s(edge, 0., 0.)
    positions = {}
    for i in ids:
        q = GeomAPI_ProjectPointOnCurve(gp_Pnt(*points[i]), curve, lo, hi)
        if q.NbPoints() and q.LowerDistance() < .001:
            positions[i] = (q.LowerDistanceParameter() - lo) / (hi - lo)
    distances = {}
    for t, u in ((lo, 0.), (hi, 1.)):
        dist = np.linalg.norm(points[ids] - curve.Value(t).Coord(), axis=1)
        k = int(np.argmin(dist))
        i = ids[k]
        # Admit a displaced trim corner only as the end of the same continuous
        # boundary chain. The ordered-segment test below rejects shortcuts.
        positions[i] = u
        distances[i] = dist[k]
    ordered = sorted(positions, key=positions.get)
    assert np.all(np.diff([positions[i] for i in ordered]) > 1e-9)
    directions = {(a, b) in outer for a, b in zip(ordered, ordered[1:])}
    assert len(directions) == 1
    assert all((a,b) in outer or (b,a) in outer for a,b in zip(ordered, ordered[1:]))
    for end, neighbor in ((ordered[0], ordered[1]), (ordered[-1], ordered[-2])):
        assert distances[end] < np.linalg.norm(points[end] - points[neighbor])
    return ordered, positions, distances, directions.pop()


class CurveSync:
    def __init__(self, key):
        self.key = key
        self.faces = {f for f, (_, _, _, loops, _) in enumerate(grid.faces, 1)
                      if any(k == key for loop in loops for k, _ in loop)}
        assert len(self.faces) == 2

    def __call__(self, points, rows, owners):
        self.prior = [points[r].copy() for r in rows]
        edge = TopoDS.Edge_s(grid.edges.FindKey(self.key))
        sides = {}
        rank = {}
        ends = {}
        for f in sorted(self.faces):
            face_rows = [r for r, owner in zip(rows, owners, strict=True) if owner + 1 == f]
            ordered, ts, distances, forward = curve_chain(points, face_rows, edge)
            sides[f] = ordered, forward
            rank.update(ts)
            ends.update(distances)
        assert len({forward for _, forward in sides.values()}) == 2
        # The two endpoints are shared topological vertices. Keep the existing
        # point closest to the CAD endpoint and retain each interior parameter.
        alias = {}
        for k in (0, -1):
            candidates = [ordered[k] for ordered, _ in sides.values()]
            winner = min(candidates, key=ends.get)
            assert ends[winner] < .001
            alias.update({i:winner for i in candidates})
        common = sorted({alias.get(i,i) for i in rank}, key=rank.get)
        assert np.all(np.diff([rank[i] for i in common]) > 1e-9)
        which = {i:k for k,i in enumerate(common)}
        insertions = {}
        for face, (ordered, forward) in sides.items():
            for x,y in zip(ordered, ordered[1:]):
                a,b = (x,y) if forward else (y,x)
                ia,ib = which[alias.get(a,a)], which[alias.get(b,b)]
                interior = common[min(ia,ib)+1:max(ia,ib)]
                insertions[face,a,b] = interior if forward else interior[::-1]
            print(f"CAD edge {self.key}, face {face}: {len(ordered)} -> {len(common)} points")
        output = []
        for row, owner in zip(rows, owners, strict=True):
            result = []
            for a,b in zip(row, np.roll(row,-1)):
                result.append(alias.get(a,a))
                result.extend(insertions.get((owner+1,a,b), ()))
            assert len(set(result)) == len(result)
            output.append(result)
        self.expected = {self.key:(self.faces, points[common].copy())}
        print("Maximum endpoint displacement mm:", max(np.linalg.norm(points[i]-points[j]) for i,j in alias.items()))
        verify(output, points, owners, self.expected)
        return IndexRows(np.concatenate(output), np.r_[0,np.cumsum(list(map(len,output)))]), owners


def run(folder, prior, *, round_number=221, rebuild_face=None, order_quad=None, reposition=None,
        baseline_positions=None, merge_strips=None, order_new_strip=None, reorder_peaks=None, score_faces=(10, 2, 1, 5, 7)):
    sync = CurveSync(7)
    original = {}

    def transform(points, rows, owners):
        original["owners"] = owners.copy()
        rows, owners = sync(points, rows, owners)
        if rebuild_face is None:
            original["rings"] = sync.prior
            return rows, owners
        original["rings"] = [points[r] for r in rows]
        face, rebuild = rebuild_face
        chosen = [r for r, o in zip(rows, owners, strict=True) if o + 1 == face]
        replacement, reason = rebuild(face, chosen, points)
        print(f"Face {face}: {len(chosen)} -> {len(replacement)}, {reason}")
        packed, labels = [], []
        for r, owner in zip(rows, owners, strict=True):
            group = [r]
            if owner + 1 == face:
                group, replacement = replacement, []
            packed.extend(group)
            labels.extend([owner] * len(group))
        if order_quad is not None:
            original["rings"] = [points[r] for r in packed]
            original["owners"] = np.asarray(labels)
            for i, (r, owner) in enumerate(zip(packed, labels, strict=True)):
                if owner + 1 == face and len(r) == 4:
                    packed[i] = order_quad(face, r, points)
        if baseline_positions is not None:
            baseline_positions(points, packed, np.asarray(labels), sync)
        if reposition is not None or merge_strips is not None:
            original["rings"] = [points[r].copy() for r in packed]
            original["owners"] = np.asarray(labels)
        if reposition is not None:
            reposition(points, packed, np.asarray(labels), sync)
        if merge_strips is not None:
            group = [r for r, o in zip(packed, labels, strict=True) if o + 1 == face]
            merged = iter(merge_strips(face, group, points))
            output, groups = [], []
            for row, owner in zip(packed, labels, strict=True):
                if owner + 1 == face:
                    row = next(merged, None)
                if row is not None:
                    output.append(row)
                    groups.append(owner)
            assert next(merged, None) is None
            packed, labels = output, groups
            if order_new_strip is not None:
                original["rings"] = [points[r].copy() for r in packed]
                original["owners"] = np.asarray(labels)
                before = set(map(tuple, group))
                index, = [i for i, (r, owner) in enumerate(zip(packed, labels, strict=True))
                          if owner + 1 == face and tuple(r) not in before]
                ordered = order_new_strip(face, index, packed[index], points)
                assert any(np.array_equal(np.roll(packed[index], shift), ordered)
                           for shift in range(len(ordered)))
                packed[index] = ordered
        if reorder_peaks is not None:
            original["rings"] = [points[r].copy() for r in packed]
            original["owners"] = np.asarray(labels)
            packed = reorder_peaks(points, packed, original["owners"])
        return IndexRows(np.concatenate(packed), np.r_[0, np.cumsum(list(map(len, packed)))]), np.asarray(labels)

    actual, owners = experiment(folder, round_number=round_number, count_intervals=intersected_intervals,
                                interpolate_spacing=True, base_weights=partial(pole_weights, use_opposite_edge=True),
                                merge_rule=sparse_rail_rule, order_merged=start_at_pole,
                                place_cells=place_dividers, layout_change=transform)
    old = read_back(prior)
    for ring, expected in zip(old, original["rings"], strict=True):
        np.testing.assert_allclose(ring, expected, atol=1e-7, rtol=0)
    path = folder / f"hull4-r{round_number}-ngons.fbx"
    rows, = FBX(path).polygons()
    xyz = np.empty((max(map(max, rows))+1, 3))
    for row, ring in zip(rows, actual, strict=True):
        xyz[row] = ring
    verify(rows, xyz, owners, sync.expected)
    prior_rows, = FBX(prior).polygons()
    if merge_strips is not None:
        previous = {i: p for row, ring in zip(prior_rows, old, strict=True)
                    for i, p in zip(row, ring, strict=True)}
        assert set(previous) == set(np.concatenate(rows))
        for i, point in previous.items():
            np.testing.assert_allclose(xyz[i], point, atol=1e-7, rtol=0)
        from _hull4_whole_wire import whole_wire
        for name, mesh, labels in ((prior, old, original["owners"]), (path, actual, owners)):
            print(name.stem)
            whole_wire(mesh, labels)
    elif reposition is not None:
        assert prior_rows == rows
    elif order_quad is not None:
        for a, b in zip(prior_rows, rows, strict=True):
            assert len(a) == len(b) and any(np.array_equal(np.roll(a, k), b) for k in range(len(a)))
        for a, b in zip(old, actual, strict=True):
            start, = np.flatnonzero(np.linalg.norm(b - a[0], axis=1) < 1e-7)
            np.testing.assert_allclose(a, np.roll(b, -start, axis=0), atol=1e-7, rtol=0)
    changed = sync.faces if rebuild_face is None else {rebuild_face[0]}
    if reorder_peaks is not None:
        np.testing.assert_array_equal(original["owners"], owners)
        for before, after in zip(prior_rows, rows, strict=True):
            assert len(before) == len(after)
            if before != after:
                assert any(np.array_equal(np.roll(before, shift), after) for shift in range(len(before)))
        changed = {int(o)+1 for o, a, b in zip(owners, prior_rows, rows, strict=True) if a != b}
        for f in changed:
            assert boundary_incidence(prior, owners, f) == boundary_incidence(path, owners, f)
    unchanged_before = [r for o,r in zip(original["owners"],prior_rows,strict=True) if o+1 not in changed]
    unchanged_after = [r for o,r in zip(owners,rows,strict=True) if o+1 not in changed]
    assert unchanged_before == unchanged_after
    if rebuild_face is not None:
        face = rebuild_face[0]
        before = boundary_incidence(prior, original["owners"], face)
        after = boundary_incidence(path, owners, face)
        assert before is not None and before == after
        paired = sum(v == (1, 0) for v in after.values())
        print(f"Face {face} read-back retained {len(after)} boundary segments, {paired} paired")
    compare((prior,path), (old,actual), (original["owners"],owners), folder/f"hull4-r{round_number}-seam.png",
            faces=score_faces, show_vertices=True)
    return actual, owners


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("prior", type=Path)
    args = parser.parse_args()
    run(args.output,args.prior)
