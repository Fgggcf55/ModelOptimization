"""Keep the root-strip stations, inserting shared endpoints into the original CAD rails."""
import argparse
from pathlib import Path

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.TopoDS import TopoDS
from shapely.geometry import Polygon
from shapely import union_all

import _r196_trim_grid as grid
from _r200_hull4_compare import read_back
from _r220_boundary_strips import boundary, boundary_incidence
from _r221_sync_curve import CurveSync, curve_chain
from _r230_root_strips import load_prior, root_stations, strip_lines, export_and_compare


def insert_rails(points, rows, owners, count, *, face=10, rails=(11, 7), axis=0, stations=None, trace=None):
    group = [r for r,o in zip(rows,owners,strict=True) if o == face - 1]
    surface, bounds, *_ = grid.faces[face - 1]
    xyz = list(points)
    chords, insert, expected = [], {}, {}
    for key in rails:
        edge = TopoDS.Edge_s(grid.edges.FindKey(key))
        if trace is None:
            chain, *_ = curve_chain(points, group, edge)
        else:
            chain, *_ = trace(points, group, key, BRepAdaptor_Curve(edge))
        uv, = grid.C._surface_uv(surface,bounds,[points[chain]])
        before = np.asarray(uv)[:,axis]
        forward = before[0] < before[-1]
        if not forward:
            chain, before = chain[::-1], before[::-1]
        assert np.all(np.diff(before) > 0)
        if stations is None:
            assert axis == 0
            stations = root_stations(surface,bounds,before[0],before[-1],count)[1:-1]
        curve = BRepAdaptor_Curve(edge)
        added, ends = {}, []
        for station in stations:
            nearest = np.argmin(abs(before - station))
            if abs(before[nearest] - station) < 1e-7:
                ends.append(chain[nearest])
                continue
            i = np.searchsorted(before, station)
            assert 0 < i < len(chain)
            lo, hi = curve.FirstParameter(),curve.LastParameter()
            for _ in range(36):
                t = .5 * (lo + hi)
                value = curve.Value(t).Coord()
                coords, = grid.C._surface_uv(surface,bounds,[[value]])
                value_on_axis = coords[0][axis]
                if (value_on_axis < station) == forward:
                    lo = t
                else:
                    hi = t
            assert abs(value_on_axis - station) < 1e-7
            new = len(xyz)
            xyz.append(value)
            added.setdefault(i,[]).append(new)
            ends.append(new)
        expanded = [chain[0]]
        for i, (a,b) in enumerate(zip(chain,chain[1:]),1):
            extra = added.get(i,[])
            insert[a,b] = extra
            insert[b,a] = extra[::-1]
            expanded.extend([*extra,b])
        expected[key] = (CurveSync(key).faces,np.asarray([xyz[j] for j in expanded]))
        chords.append(ends)
    return np.asarray(xyz), list(zip(*chords,strict=True)), insert, expected


def split_outer_loop(rows, chords):
    outer = boundary(rows)
    assert outer
    successor = dict(outer)
    cycle = [min(successor)]
    for _ in range(len(outer)-1):
        cycle.append(successor[cycle[-1]])
    assert successor[cycle[-1]] == cycle[0] and len(set(cycle)) == len(outer)
    cells = [cycle]
    for a,b in chords:
        i, = [i for i,cell in enumerate(cells) if a in cell and b in cell]
        cell = cells.pop(i)
        lo, hi = sorted((cell.index(a),cell.index(b)))
        cells.extend([cell[lo:hi+1], cell[hi:] + cell[:lo+1]])
    assert boundary(cells) == outer
    return cells


def align_loop_order(cells, xyz, reference):
    surface, bounds, *_ = grid.faces[9]
    ref_uv = [np.asarray(uv) for uv in grid.C._surface_uv(surface,bounds,reference)]
    coords = [np.asarray(uv) for uv in grid.C._surface_uv(surface,bounds,[xyz[r] for r in cells])]
    mapping = {}
    for i,j in zip(sorted(range(len(cells)),key=lambda i: coords[i][:,0].min()),
                   sorted(range(len(reference)),key=lambda j: ref_uv[j][:,0].min()), strict=True):
        np.testing.assert_allclose([coords[i][:,0].min(),coords[i][:,0].max()],
                                   [ref_uv[j][:,0].min(),ref_uv[j][:,0].max()], atol=1e-7,rtol=0)
        start = int(np.argmin(np.linalg.norm(coords[i] - ref_uv[j][0],axis=1)))
        mapping[j] = np.roll(cells[i],-start)
    polygons = [Polygon(uv) for uv in coords]
    assert all(p.is_valid for p in polygons) and sum(p.area for p in polygons) - union_all(polygons).area < 1e-8
    return [mapping[j] for j in range(len(cells))]


def run(prior, reference, output):
    points, rows, owners = load_prior(prior)
    ref_points, ref_rows, ref_owners = load_prior(reference)
    ref = [ref_points[r] for r,o in zip(ref_rows,ref_owners,strict=True) if o==9]
    xyz, chords, inserts, expected = insert_rails(points,rows,owners,len(ref))
    expanded = [[k for a,b in zip(row,np.roll(row,-1)) for k in (a,*inserts.get((a,b),()))] for row in rows]
    cells = split_outer_loop([r for r,o in zip(expanded,owners,strict=True) if o==9],chords)
    replacement = iter(align_loop_order(cells,xyz,ref))
    after = [next(replacement) if o==9 else row for row,o in zip(expanded,owners,strict=True)]
    assert next(replacement,None) is None
    np.testing.assert_array_equal(xyz[:len(points)],points)
    for old, new, owner in zip(rows,after,owners,strict=True):
        if owner != 9:
            assert [v for v in new if v<len(points)] == old
    np.testing.assert_allclose(strip_lines(xyz,after,owners),strip_lines(ref_points,ref_rows,ref_owners),atol=1e-7,rtol=0)
    print(f"{len(xyz)-len(points)} new CAD boundary points, no existing point moved; all 13 face 10 cuts reproduce the reference")
    export_and_compare(output,reference,231,xyz,after,owners,read_back(reference),ref_owners,expected)
    path = output / "hull4-r231-ngons.fbx"
    for f in (2,4,10):
        original = boundary_incidence(prior,owners,f)
        decoded = boundary_incidence(path,owners,f)
        assert original is not None and decoded is not None
        expanded_boundary = {}
        for (a,b), incidence in original.items():
            chain = [a, *inserts.get((a,b),()), b]
            expanded_boundary.update({(u,v):incidence for u,v in zip(chain,chain[1:])})
        assert decoded == expanded_boundary
        print(f"Face {f}: {len(original)} -> {len(decoded)} boundary segments, "
              f"{sum(v == (1,0) for v in decoded.values())} oppositely paired")
    for f in (24,25):
        assert boundary_incidence(prior,owners,f)==boundary_incidence(path,owners,f)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("prior",type=Path)
    parser.add_argument("reference",type=Path)
    args = parser.parse_args()
    run(args.prior,args.reference,args.output)
