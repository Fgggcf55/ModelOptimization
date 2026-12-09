"""Lay the CAD two-column arc grid on welded native boundary rails."""
import argparse
from pathlib import Path

import numpy as np
from shapely.geometry import Polygon
from shapely import union_all

import _r196_trim_grid as grid
from _r220_boundary_strips import boundary, boundary_incidence
from _r230_root_strips import export_and_compare, load_prior
from _r231_insert_stations import insert_rails, split_outer_loop
from _r251_native_long_rail import monotone_rail
from _r297_align_rectangular_rims import rim_expected


def expand(rows, inserts):
    return [[v for a, b in zip(row, np.roll(row, -1)) for v in (a, *inserts.get((a,b), ()))] for row in rows]


def rebuild(xyz, rows, owners, face):
    surface, bounds, _, loops, _ = grid.faces[face-1]
    rails = [[], []]
    for key, _ in loops[0]:
        samples = grid.C._edge_samples(grid.edges.FindKey(key), 2)
        (ends,) = grid.C._surface_uv(surface, bounds, [[samples[0], samples[-1]]])
        span = np.abs(np.diff(ends,axis=0)[0]) / np.subtract(bounds[1::2], bounds[::2])
        rails[int(np.argmax(span))].append(key)
    axes = []
    chords = []
    initial_count = len(xyz)
    for axis, keys in enumerate(rails):
        assert len(keys) == 2
        count = grid.C._axis_count(surface, bounds, axis, grid.policy, 232492)
        curve, lo, hi = grid.C._iso(surface, bounds, axis, .5)
        stations = grid.C._parameters(curve, count, lo, hi)[1:-1]
        xyz, cuts, inserts, _ = insert_rails(xyz, rows, owners, count, face=face, rails=keys,
                                              axis=axis, stations=stations, trace=monotone_rail)
        rows = expand(rows, inserts)
        axes.append(stations)
        chords.append(cuts)
    u, = axes[0]
    ends, = chords[0]
    group = [r for r,o in zip(rows,owners) if o+1 == face]
    bands = split_outer_loop(group, chords[1])
    points = list(xyz)
    divides = {}
    cross = set(ends)
    for (a,b), v in zip(chords[1], axes[1], strict=True):
        index = len(points)
        points.append(surface.Value(float(u),float(v)).Coord())
        cross.add(index)
        divides[a,b] = divides[b,a] = (index,)
    cells = []
    for band in expand(bands, divides):
        a,b = sorted(cross.intersection(band), key=band.index)
        left, right = band.index(a), band.index(b)
        cells.extend((band[left:right+1],band[right:]+band[:left+1]))
    assert boundary(cells) == boundary(group)
    points = np.asarray(points)
    uv = grid.C._surface_uv(surface,bounds,[points[r] for r in cells])
    patches = [Polygon(p) for p in uv]
    assert all(p.is_valid and p.area > 0 for p in patches)
    assert abs(sum(p.area for p in patches)-union_all(patches).area) < 1e-8
    first = int(np.flatnonzero(owners == face-1)[0])
    others = [r for r,o in zip(rows,owners) if o+1 != face]
    result = others[:first]+cells+others[first:]
    labels = np.insert(owners[owners!=face-1],first,[face-1]*len(cells))
    print(f'Face {face}: {len(chords[0])+1} x {len(chords[1])+1} cells; {len(xyz)-initial_count} new rim, {len(points)-len(xyz)} new interior points')
    return points, result, labels


def run(prior, output, round_number=298):
    original, old, previous = load_prior(prior)
    xyz, rows, owners = original, old, previous
    for face in (3,6):
        xyz, rows, owners = rebuild(xyz, rows, owners, face)
    np.testing.assert_array_equal(xyz[:len(original)], original)
    expected = rim_expected(xyz, rows, owners)
    export_and_compare(output, prior, round_number, xyz, rows, owners,[original[r] for r in old], previous,
                       expected,score_faces=(3,6,10,1,5,7,24,25),patch_faces=(1,2,3,4,5,6,7,8,9,10),error_face=3)
    path = output/f'hull4-r{round_number}-ngons.fbx'
    for face in (3,6):
        inc = boundary_incidence(path, owners, face)
        assert inc and set(inc.values()) == {(1,0)}
        print(f'Face {face}: all {len(inc)} rim segments reverse paired')
    for face in range(1, len(grid.faces)+1):
        if face in (3,6):
            continue
        a = [r for r,o in zip(old,previous) if o+1==face]
        b = [r for r,o in zip(rows,owners) if o+1==face]
        for before,after in zip(a,b,strict=True):
            assert before == [v for v in after if v<len(original)]
    print('Verified other editable loops and both native rims')


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('prior',type=Path)
    args=parser.parse_args()
    run(args.prior,args.output)
