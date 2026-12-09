"""Restore the prior two-row seam only in merged strips above the CAD distance limit."""
import argparse
from pathlib import Path

import numpy as np

import _r196_trim_grid as grid
from _hull4_peak_faces import locate_peaks
from _r220_boundary_strips import boundary, boundary_incidence
from _r228_peak_loops import LIMIT
from _r230_root_strips import export_and_compare, load_prior


def run(prior, original, output, *, face=26, round_number=255):
    points, rows, owners = load_prior(prior)
    baseline_xyz, baseline_rows, baseline_owners = load_prior(original)
    np.testing.assert_array_equal(points, baseline_xyz)
    source = [r for r,o in zip(baseline_rows, baseline_owners, strict=True) if o+1 == face]
    before = [points[r] for r in rows]
    peaks = locate_peaks(prior, before, owners, LIMIT)
    affected = sorted({entry[2] for entry in peaks if entry[1] == face})
    assert affected and all(owners[i]+1 == face for i in affected)
    after, updated = [], []
    for i, (row, owner) in enumerate(zip(rows, owners, strict=True)):
        if i in affected:
            candidates = [old for old in source if set(old) <= set(row)]
            assert len(candidates) == 2 and boundary(candidates) == boundary([row])
            print(f"Restoring two original cells inside merged polygon {i}")
        else:
            candidates = [row]
        after.extend(candidates)
        updated.extend([owner] * len(candidates))
    updated = np.array(updated)
    print(f"Only {len(affected)} over-limit strips split; zero new or moved points")
    export_and_compare(output, prior, round_number, points, after, updated, before, owners, {},
                       score_faces=(face, 28 if face == 26 else 26, 24, 25), patch_faces=(face,), error_face=face)
    path = output / f"hull4-r{round_number}-ngons.fbx"
    for f in range(1, len(grid.faces)+1):
        assert boundary_incidence(prior,owners,f) == boundary_incidence(path,updated,f), f
    print("Verified unchanged boundary incidence on all 31 CAD faces")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("prior", type=Path)
    parser.add_argument("original", type=Path, help="FBX before merging the rows")
    args = parser.parse_args()
    run(args.prior, args.original, args.output)
