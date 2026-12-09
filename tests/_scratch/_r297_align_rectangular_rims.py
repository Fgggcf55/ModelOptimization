"""Share all existing native rail stations around the two rectangular band faces."""
import argparse
from pathlib import Path

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.TopoDS import TopoDS

import _r196_trim_grid as grid
from _r201_seams import verify
from _r220_boundary_strips import boundary, boundary_incidence
from _r221_sync_curve import CurveSync
from _r230_root_strips import export_and_compare, load_prior
from _r251_native_long_rail import monotone_rail


def rim_expected(xyz, rows, owners, faces=(3, 6)):
    expected = {}
    for face in faces:
        group = [r for r, o in zip(rows, owners, strict=True) if o + 1 == face]
        for key, _ in grid.faces[face - 1][3][0]:
            curve = BRepAdaptor_Curve(TopoDS.Edge_s(grid.edges.FindKey(key)))
            chain, _, _ = monotone_rail(xyz, group, key, curve)
            expected[key] = CurveSync(key).faces, xyz[chain]
    return expected


def run(prior, output, round_number=297):
    xyz, rows, owners = load_prior(prior)
    result = rows
    for key in (6, 9, 4, 15):
        sync = CurveSync(key)
        updated, labels = sync(xyz, result, owners)
        np.testing.assert_array_equal(labels, owners)
        result = [list(row) for row in updated]
    expected = rim_expected(xyz, result, owners)
    verify(result, xyz, owners, expected)
    print('Reused existing native rail controls on four unsynchronized CAD edges; zero added points')
    export_and_compare(output, prior, round_number, xyz, result, owners, [xyz[r] for r in rows], owners,
                       expected, score_faces=(3, 6, 10, 1, 5, 7, 24, 25), patch_faces=(1, 2, 3, 4, 5, 6, 10), error_face=3)
    path = output / f'hull4-r{round_number}-ngons.fbx'
    for face in (3, 6):
        inc = boundary_incidence(path, owners, face)
        assert inc and set(inc.values()) == {(1, 0)}
        print(f'Face {face}: all {len(inc)} boundary segments paired in reverse')
    for face in range(1, len(grid.faces) + 1):
        old = boundary_incidence(prior, owners, face)
        new = boundary_incidence(path, owners, face)
        if old is None:
            assert new is None
            continue
        assert sum(n == (1, 0) for n in new.values()) >= sum(n == (1, 0) for n in old.values()), face
        assert sum(n not in ((0,0),(1,0)) for n in new.values()) <= sum(n not in ((0,0),(1,0)) for n in old.values()), face
    print('Verified all 31 boundary incidence counts')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('prior', type=Path)
    args = parser.parse_args()
    run(args.prior, args.output)
