"""Rebuild simple four-sided trim faces using only the existing FBX boundary vertices."""
import argparse
from collections import Counter
from functools import partial
from pathlib import Path

import numpy as np
from shapely.geometry import Polygon
from shapely import union_all

import _r196_trim_grid as grid
from _r200_hull4_compare import read_back
from _r208_pole_spacing import pole_weights
from _r212_edge_density import experiment
from _r213_discrete_edge_intervals import intersected_intervals
from _r217_sparse_rail import sparse_rail_rule
from _r218_pole_loop_start import start_at_pole
from _r219_pole_parameters import place_dividers
from fbx_tools import FBX
from forgebridge.topology import IndexRows

STUDY = (10, 1, 5, 7)


def edge_uses(rows):
    return Counter((int(a), int(b)) for row in rows for a, b in zip(row, np.roll(row, -1)))


def boundary(rows):
    uses = edge_uses(rows)
    undirected = Counter()
    for (a, b), n in uses.items():
        undirected[tuple(sorted((a, b)))] += n
    if max(undirected.values()) > 2:
        return None
    return {(a, b) for a, b in uses if undirected[tuple(sorted((a, b)))] == 1}


def rebuild(face, rows, xyz):
    surface, bounds, _, loops, _ = grid.faces[face-1]
    edges = boundary(rows)
    if not edges or len(loops) != 1 or len(loops[0]) != 4:
        return rows, "non-simple input"
    successor = dict(edges)
    if len(successor) != len(edges) or set(successor) != set(successor.values()):
        return rows, "inconsistent boundary winding"
    first = min(successor)
    cycle = [first]
    while successor[cycle[-1]] != first:
        cycle.append(successor[cycle[-1]])
    if len(cycle) != len(edges):
        return rows, "multiple boundary cycles"
    uv, = grid.C._surface_uv(surface, bounds, [xyz[cycle]])
    uv = (np.asarray(uv) - bounds[::2]) / (np.asarray(bounds[1::2]) - bounds[::2])
    domain = Polygon(uv)
    if not domain.is_valid:
        return rows, "invalid trim projection"
    # Trace the four true CAD corners on the existing FBX boundary.
    corners = []
    for key, reverse in loops[0]:
        pts = grid.C._edge_samples(grid.edges.FindKey(key), grid.counts[key], grid.extra.get(key))
        dist = np.linalg.norm(xyz[cycle] - pts[-1 if reverse else 0], axis=1)
        if min(dist) > 0.001:
            return rows, "missing CAD corner"
        corners.append(int(np.argmin(dist)))
    corners = sorted(set(corners))
    if len(corners) != 4:
        return rows, "coincident CAD corners"
    chains = []
    for a, b in zip(corners, corners[1:] + corners[:1]):
        chains.append(np.arange(a, b + 1) if b > a else np.r_[np.arange(a, len(cycle)), np.arange(b + 1)])
    # The denser opposite pair carries the longitudinal CAD sampling.
    k = int(len(chains[1]) + len(chains[3]) > len(chains[0]) + len(chains[2]))
    left, right = chains[k], chains[k+2][::-1]
    axis = int(np.argmax(np.abs(uv[left[-1]] - uv[left[0]])))
    sign = np.sign(uv[left[-1],axis] - uv[left[0],axis])
    if any(np.any(sign * np.diff(uv[ch,axis]) <= 0) for ch in (left, right)):
        return rows, "non-monotone rail"
    if len(left) <= len(right):
        pairs = [(i, right[np.argmin(abs(uv[right,axis] - uv[i,axis]))]) for i in left[1:-1]]
    else:
        pairs = [(left[np.argmin(abs(uv[left,axis] - uv[j,axis]))], j) for j in right[1:-1]]
    # End caps can contain additional native edge samples. Split the oriented
    # loop by noncrossing chords; each original boundary segment survives.
    cells = [list(range(len(cycle)))]
    for i, j in pairs:
        if i in left[[0,-1]] or j in right[[0,-1]]:
            continue
        remaining = cells.pop()
        if i not in remaining or j not in remaining:
            return rows, "crossing rail matches"
        a, b = sorted((remaining.index(i), remaining.index(j)))
        part, rest = remaining[a:b+1], remaining[b:] + remaining[:a+1]
        if min(len(part), len(rest)) < 3:
            cells.append(remaining)
            continue
        if left[-1] in part:
            part, rest = rest, part
        cells.extend([part, rest])
    pieces = [Polygon(uv[row]) for row in cells]
    if (not all(p.is_valid and p.area > 0 for p in pieces)
            or union_all(pieces).symmetric_difference(domain).area > 1e-8
            or abs(sum(p.area for p in pieces) - domain.area) > 1e-8):
        return rows, "invalid strip coverage"
    result = [np.asarray(cycle)[row] for row in cells]
    assert boundary(result) == edges
    return result, f"{len(edges)} oriented boundary segments preserved"


class StripTrial:
    def __call__(self, points, rows, owners):
        self.original_owners = owners.copy()
        self.original_rows = list(rows)
        self.points = points
        by_face = {}
        for f in STUDY:
            old = [row for row, o in zip(rows, owners) if o+1 == f]
            by_face[f], reason = rebuild(f, old, points)
            print(f"Face {f}: {len(old)} -> {len(by_face[f])}, {reason}")
        output, labels = [], []
        for row, o in zip(rows, owners, strict=True):
            if o+1 in STUDY:
                group = by_face.pop(o+1, [])
            else:
                group = [row]
            output.extend(group)
            labels.extend([o] * len(group))
        return IndexRows(np.concatenate(output), np.r_[0,np.cumsum(list(map(len, output)))]), np.asarray(labels)


def boundary_incidence(path, owners, face):
    polygons, = FBX(path).polygons()
    own = [p for p, o in zip(polygons, owners, strict=True) if o+1 == face]
    outside = edge_uses(p for p, o in zip(polygons, owners, strict=True) if o+1 != face)
    edges = boundary(own)
    if edges is None:
        return None
    return {(a, b): (outside[b, a], outside[a, b]) for a, b in edges}


def run(folder, prior):
    trial = StripTrial()
    actual, owners = experiment(folder, round_number=220, count_intervals=intersected_intervals,
                                interpolate_spacing=True, base_weights=partial(pole_weights, use_opposite_edge=True),
                                merge_rule=sparse_rail_rule, order_merged=start_at_pole,
                                place_cells=place_dividers, layout_change=trial)
    from _r220_strip_score import compare
    old = read_back(prior)
    for ring, ids in zip(old, trial.original_rows, strict=True):
        np.testing.assert_allclose(ring, trial.points[ids], atol=1e-7, rtol=0)
    candidate = folder / "hull4-r220-ngons.fbx"
    for f in STUDY:
        before = boundary_incidence(prior, trial.original_owners, f)
        after = boundary_incidence(candidate, owners, f)
        assert before == after, f
        if after is not None:
            print(f"Face {f} read-back boundary incidence (reverse, same): {Counter(after.values())}")
    compare((prior, candidate), (old, actual), (trial.original_owners, owners),
            folder/"hull4-r220-strips.png")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("prior", type=Path)
    args = parser.parse_args()
    run(args.output, args.prior)
