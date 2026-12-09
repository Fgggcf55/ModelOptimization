"""Move a cap's transverse stations onto native dyadic intervals at the same strip budget."""
import argparse
from pathlib import Path

import numpy as np
from OCP.gp import gp_Pnt, gp_Vec

import _r196_trim_grid as grid
from _r220_boundary_strips import boundary, boundary_incidence
from _r230_root_strips import export_and_compare, load_prior
from _r231_insert_stations import split_outer_loop
from _r249_native_strip_spacing import cut_stations
from _r256_guarded_cap import guarded_layout


def normal_profiles(surface, bounds, us):
    profiles = []
    for fraction in (.1, .5, .9):
        v = bounds[2] + fraction * (bounds[3] - bounds[2])
        normals = []
        # Take the one-sided normal at a collapsed end.
        for u in np.clip(us, us[0] + np.ptp(us)*1e-8, us[-1] - np.ptp(us)*1e-8):
            p, du, dv = gp_Pnt(), gp_Vec(), gp_Vec()
            surface.D1(u, v, p, du, dv)
            normals.append(du.Crossed(dv).Normalized().Coord())
        ns = np.asarray(normals)
        turns = np.degrees(np.arccos(np.clip((ns[1:]*ns[:-1]).sum(1), -1., 1.)))
        profiles.append(np.r_[0., np.cumsum(turns)])
    return np.asarray(profiles)


def bisect_profile(us, accumulated, count, roots=1):
    stops = list(range(0, len(us), (len(us)-1)//roots))
    assert len(stops) == roots+1 and stops[-1] == len(us)-1
    while len(stops) <= count:
        order = np.argmax([max(accumulated[:,b] - accumulated[:,a]) for a,b in zip(stops, stops[1:])])
        a, b = stops[order:order+2]
        assert b-a >= 2
        stops.insert(order+1, (b+a)//2)
    print(f"{count} CAD intervals; profile turns {accumulated[:,-1].round(4)}; native cuts", us[stops[1:-1]].round(6))
    return us[stops[1:-1]]


def native_stations(surface, bounds, count):
    us = np.linspace(*bounds[:2], 257)
    return bisect_profile(us,normal_profiles(surface,bounds,us),count)


def prepare_rows(xyz, rows, owners, face, station_rule):
    source = [r for r,o in zip(rows,owners,strict=True) if o+1 == face]
    surface,bounds,*_ = grid.faces[face-1]
    middle = (bounds[2]+bounds[3])/2
    ids = np.unique(np.concatenate(source))
    coords, = grid.C._surface_uv(surface,bounds,[xyz[ids]])
    uv = np.asarray(coords)
    ridge = ids[np.abs(uv[:,1] - middle) < 1e-6]
    end, = ids[np.abs(uv[:,0] - bounds[1]) < 1e-6]
    start, = ids[(np.abs(uv[:,0] - bounds[0]) < 1e-6) & (np.abs(uv[:,1]-middle) < 1e-6)]
    stops = station_rule(surface,bounds,len(set(ridge) | {end})-1)
    points, inserts, chords = cut_stations(xyz,source,surface,bounds,stops)
    expanded = [[v for a,b in zip(row,np.roll(row,-1)) for v in (a,*inserts.get((a,b),()))] for row in rows]
    rim_count = len(points)-len(xyz)
    points,output,labels = span_rows(points,expanded,owners,face,chords,stops,start,end)
    print(f"New rim points {rim_count}, interior ridge points {len(stops)}, old point movement 0")
    return points, output, labels, inserts


def span_rows(points, expanded, owners, face, chords, stops, start, end):
    surface,bounds,*_ = grid.faces[face-1]
    middle = (bounds[2]+bounds[3])/2
    strips = split_outer_loop([r for r,o in zip(expanded,owners,strict=True) if o+1 == face],chords)
    spine = {int(start),int(end)}
    divider = {}
    extra = []
    for station,(a,b) in zip(stops,chords,strict=True):
        idx = len(points)+len(extra)
        extra.append(surface.Value(station,middle).Coord())
        divider[a,b] = divider[b,a] = [idx]
        spine.add(idx)
    points = np.vstack((points, extra))
    pairs = []
    for strip in strips:
        ring = [v for a,b in zip(strip,np.roll(strip,-1)) for v in (a,*divider.get((a,b),()))]
        a,b = sorted(spine.intersection(ring))
        pairs.extend(split_outer_loop([ring],[(a,b)]))
    target = np.flatnonzero(owners == face-1)[0]
    output = [r for r,o in zip(expanded,owners,strict=True) if o+1 != face]
    output[target:target] = pairs
    labels = np.insert(owners[owners!=face-1],target,[face-1]*len(pairs))
    assert boundary(pairs) == boundary(strips)
    return points,output,labels



def run(prior, output, *, face=26, round_number=257, station_rule=native_stations):
    xyz, rows, owners = load_prior(prior)
    points, source, labels, inserts = prepare_rows(xyz,rows,owners,face,station_rule)
    final, updated = guarded_layout(prior,points,source,labels,face)
    export_and_compare(output, prior, round_number, points, final, updated, [xyz[r] for r in rows], owners, {},
                       score_faces=(face,28 if face==26 else 26,23,24,25), patch_faces=(face,), error_face=face)
    path = output / f"hull4-r{round_number}-ngons.fbx"
    for f in range(1,len(grid.faces)+1):
        original = boundary_incidence(prior,owners,f)
        actual = boundary_incidence(path,updated,f)
        if original is None:
            assert actual is None
            continue
        expected = {}
        for (a,b),n in original.items():
            chain = [a,*inserts.get((a,b),()),b]
            expected.update(dict.fromkeys(zip(chain,chain[1:]),n))
        assert actual == expected, f
        if f == face:
            print(f"Paired rim {sum(n==(1,0) for n in actual.values())}/{len(actual)}")
    print("Verified boundary incidence on all 31 CAD faces")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("prior", type=Path)
    args = parser.parse_args()
    run(args.prior,args.output)
