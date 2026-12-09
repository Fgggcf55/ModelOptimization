"""Keep regular root strips, then bisect the interval with the largest CAD normal turn."""
import argparse
import hashlib
from pathlib import Path
from shutil import copyfile

import numpy as np
from OCP.gp import gp_Pnt, gp_Vec

import _r196_trim_grid as grid
import _r200_hull4_compare as product
from _hull4_peak_faces import locate_peaks
from _hull4_whole_wire import whole_wire
from _r201_seams import verify, write_ngons
from _r220_strip_score import compare
from _r220_boundary_strips import boundary_incidence, edge_uses
from _r221_sync_curve import CurveSync
from _r223_moi_deviation import compare_reference
from _r225_normal_stations import check_patches, redistribute
from _r228_peak_loops import LIMIT
from fbx_tools import FBX
from forgebridge.topology import IndexRows
from wire_diff import read


def accumulated_turn(surface, bounds, lo, hi, *, axis=0):
    angles = []
    for fraction in (.1, .5, .9):
        cross = 2 * (1-axis)
        across = bounds[cross] + fraction * (bounds[cross+1] - bounds[cross])
        normals = []
        for u in np.linspace(lo, hi, 33):
            p, du, dv = gp_Pnt(), gp_Vec(), gp_Vec()
            uv = (u, across) if axis == 0 else (across, u)
            surface.D1(*uv, p, du, dv)
            normals.append(du.Crossed(dv).Normalized().Coord())
        normals = np.asarray(normals)
        angles.append(np.rad2deg(np.arccos(np.clip((normals[1:] * normals[:-1]).sum(1), -1, 1))).sum())
    return np.asarray(angles)


def root_stations(surface, bounds, lo, hi, count, *, axis=0, dyadic=False):
    turn = accumulated_turn(surface, bounds, lo, hi, axis=axis)
    roots = min(count, max(1, int(np.ceil(turn.mean() / grid.policy[0]))))
    if dyadic:
        roots = 1 << min((roots-1).bit_length(), int(count).bit_length()-1)
    print(f"Mean integrated CAD turn {turn.mean():.4f} degrees, {roots} regular root intervals")
    stations = list(np.linspace(lo, hi, roots + 1))
    while len(stations) <= count:
        costs = [max(accumulated_turn(surface, bounds, a, b, axis=axis)) for a, b in zip(stations, stations[1:])]
        i = np.argmax(costs)
        stations.insert(i + 1, .5 * (stations[i] + stations[i+1]))
    return np.asarray(stations)


def load_prior(path):
    points, rows = product.read_control_mesh(path)
    with np.load(path.with_suffix(".owners.npz")) as manifest:
        assert str(manifest["sha256"]) == hashlib.sha256(path.read_bytes()).hexdigest()
        owners = manifest["owners"]
    assert len(owners) == len(rows)
    return points, rows, owners


def strip_lines(points, rows, owners):
    uses = edge_uses(r for r, o in zip(rows, owners, strict=True) if o == 9)
    surface, bounds, *_ = grid.faces[9]
    edges = []
    for a, b in uses:
        if a < b and (b, a) in uses:
            uv, = grid.C._surface_uv(surface, bounds, [points[[a,b]]])
            low, high = sorted(uv, key=lambda p: p[1])
            assert high[1] - low[1] > .9
            edges.append([low, high])
    return np.array(sorted(edges, key=lambda line: line[0][0]))


def export_and_compare(output, prior, round_number, points, rows, owners, before, previous_owners, expected,
                       *, score_faces=(10,2,4,1,5,7), patch_faces=(2,4,10), error_face=10):
    output.mkdir(parents=True, exist_ok=True)
    stem = f"hull4-r{round_number}"
    path = output / f"{stem}-ngons.fbx"
    glb = output / "hull4-def9.glb"
    copyfile(prior.parent / glb.name, glb)
    packed = IndexRows(np.concatenate(rows), np.r_[0,np.cumsum(list(map(len, rows)))])
    write_ngons(glb, path, points, packed)
    xyz, decoded = product.read_control_mesh(path)
    for original, imported in zip(rows, decoded, strict=True):
        np.testing.assert_array_equal(original, imported)
    np.testing.assert_allclose(xyz, points, atol=1e-7, rtol=0)
    verify(decoded, xyz, owners, expected)
    actual = [xyz[r] for r in decoded]
    print("Actual FBX", FBX(path).counts())
    np.savez(path.with_suffix(".owners.npz"), owners=owners, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    check_patches(actual, owners, patch_faces)
    verts, polys = read(product.ORACLE / "hull4_moi.obj")
    ref = [verts[r][:,[0,2,1]] * [1,-1,1] for r in polys]
    product.draw_comparison(output / f"{stem}-comparison.png", ref, actual,
                            product.measure_faces(actual,owners), product_label=f"ForgeBridge R{round_number} FBX (ngons)")
    whole_wire(actual,owners)
    compare((prior,path), (before,actual), (previous_owners,owners), output / f"{stem}-seam.png",
            faces=score_faces, show_vertices=True)
    compare_reference(error_face,path,actual,owners,output / f"{stem}-error.png")
    peaks = locate_peaks(path,actual,owners,LIMIT)
    print("Remaining above-limit display triangles",len(peaks))


def run(prior, output):
    points, rows, owners = load_prior(prior)
    before = [points[r].copy() for r in rows]
    sync = CurveSync(7)
    sync.expected = {}
    redistribute(points, rows, owners, sync, build_stations=root_stations)
    cuts = strip_lines(points, rows, owners)
    assert len(cuts) == 13
    np.testing.assert_allclose(cuts[:,0,0], cuts[:,1,0], atol=1e-7, rtol=0)
    export_and_compare(output, prior, 230, points, rows, owners, before, owners, sync.expected)
    path = output / "hull4-r230-ngons.fbx"
    for f in (2,4,10,24,25):
        assert boundary_incidence(prior, owners, f) == boundary_incidence(path, owners, f)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("prior", type=Path)
    args = parser.parse_args()
    run(args.prior, args.output)
