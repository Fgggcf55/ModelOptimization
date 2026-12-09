"""Reduce global FBX display error by changing only loop starts of over-limit polygons."""
import argparse
import hashlib
from functools import partial
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

import _r196_trim_grid as grid
import _r227_strip_loop
from _hull4_peak_faces import locate_peaks
from _hull4_triangle_grade import gap
from _r200_hull4_compare import read_back
from _r220_boundary_strips import rebuild
from _r221_sync_curve import run
from _r223_moi_deviation import compare_reference
from _r223_quad_diagonal import order_quad
from _r224_rail_stations import align_rail
from _r226_merge_strips import merge_pair
from _r228_patch_compare import patch_compare
from fbx_tools import FBX

# The frozen maximum is published to three decimal places.
LIMIT = 14.4705


def prior_loop(face, index, row, points, *, prior_rows):
    previous = prior_rows[index]
    assert len(previous) == len(row) and any(np.array_equal(np.roll(row,k), previous) for k in range(len(row)))
    return np.asarray(previous)


def rank_loops(ring, triangles):
    # These are the product grader's centroid and three edge midpoints per triangle.
    coords = ring[triangles]
    probes = np.concatenate([coords.mean(2, keepdims=True), (coords + np.roll(coords,-1,axis=2))*.5], axis=2)
    unique, inverse = np.unique(probes.reshape(-1,3), axis=0, return_inverse=True)
    near = np.full(len(unique), np.inf)
    for surface, *_ in grid.faces:
        near = np.minimum(near, gap(surface, unique))
    distances = near[inverse].reshape(probes.shape[:-1])
    return distances.max(axis=(1,2))


def reorder(points, rows, owners, *, prior, targets):
    rings = read_back(prior)
    decoded, = FBX(prior).polygons()
    for row, actual_ids, ring in zip(rows, decoded, rings, strict=True):
        np.testing.assert_array_equal(row, actual_ids)
        np.testing.assert_allclose(points[row], ring, atol=1e-7, rtol=0)
    peaks = locate_peaks(prior, rings, owners, LIMIT)
    output = list(rows)
    targets.extend(sorted({(entry[1],entry[2]) for entry in peaks}, reverse=True))
    for _, index in targets:
        row = rows[index]
        with TemporaryDirectory() as tmp:
            dump = Path(tmp) / "loops.npz"
            subprocess.run(["blender", "-b", "--python-exit-code", "1", "-P", _r227_strip_loop.__file__,
                            "--", str(prior.resolve()), str(index), str(dump)], check=True)
            with np.load(dump) as data:
                np.testing.assert_array_equal(data["ids"], row)
                scores = rank_loops(points[row], data["triangles"])
        peak = max(entry[0] for entry in peaks if entry[2] == index)
        np.testing.assert_allclose(scores[0], peak, atol=1e-7, rtol=0)
        selected = int(np.argmin(np.round(scores, 7)))
        print(f"CAD face {owners[index]+1}, polygon {index}, cyclic peak scores mm {scores.round(4)}, start {selected}")
        output[index] = np.roll(row, -selected)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("prior", type=Path)
    args = parser.parse_args()
    prior_rows, = FBX(args.prior).polygons()
    targets = []
    actual, owners = run(args.output, args.prior, round_number=228, rebuild_face=(10, rebuild),
                         order_quad=order_quad, baseline_positions=align_rail, merge_strips=merge_pair,
                         order_new_strip=partial(prior_loop, prior_rows=prior_rows),
                         reorder_peaks=partial(reorder, prior=args.prior, targets=targets), score_faces=(27,10,2,4,1,5,7))
    path = args.output / "hull4-r228-ngons.fbx"
    np.savez(path.with_suffix(".owners.npz"), owners=owners, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    remaining = locate_peaks(path, actual, owners, LIMIT)
    print("Remaining triangles above frozen maximum:", len(remaining))
    patch_compare(args.prior, path, owners, targets, args.output / "hull4-r228-patches.png")
    compare_reference(27, path, actual, owners, args.output / "hull4-r228-error.png")


if __name__ == "__main__":
    main()
