"""Synchronize the native longitudinal CAD edge shared by Hull4 faces 1 and 7."""
import argparse
from pathlib import Path

import numpy as np

from _r220_boundary_strips import boundary_incidence
from _r221_sync_curve import CurveSync
from _r225_normal_stations import check_patches
from _r230_root_strips import export_and_compare, load_prior


def run(prior, output):
    points, rows, owners = load_prior(prior)
    sync = CurveSync(1)
    assert sync.faces == {1, 7}
    after, updated_owners = sync(points, rows, owners)
    np.testing.assert_array_equal(updated_owners, owners)
    affected = sorted({int(owner) + 1 for row, new, owner in zip(rows, after, owners, strict=True)
                       if not np.array_equal(row, new)})
    print("Affected CAD faces including endpoint aliases:", affected)
    print("Before synchronization:")
    check_patches(sync.prior, owners, affected)
    for i, owner in enumerate(owners):
        if owner + 1 in (10, 24, 25):
            np.testing.assert_array_equal(after[i], rows[i])
    export_and_compare(output, prior, 233, points, after, owners, sync.prior, owners, sync.expected,
                       score_faces=tuple(dict.fromkeys([7, 1, 5, 10, *affected])),
                       patch_faces=affected, error_face=7)
    path = output / "hull4-r233-ngons.fbx"
    for f in (10, 24, 25):
        assert boundary_incidence(path, owners, f) == boundary_incidence(prior, owners, f)
    for f in (1, 7):
        for source in (prior, path):
            incidence = boundary_incidence(source, owners, f)
            print(source.stem, f, len(incidence), "boundary segments,",
                  sum(count == (1, 0) for count in incidence.values()), "oppositely paired")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("prior", type=Path)
    args = parser.parse_args()
    run(args.prior, args.output)
