"""Join an indexed seam whose two native CAD endpoints already coincide in space."""
import argparse
from pathlib import Path

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.TopoDS import TopoDS

import _r196_trim_grid as grid
from _r201_seams import verify
from _r220_boundary_strips import boundary_incidence
from _r221_sync_curve import CurveSync
from _r230_root_strips import export_and_compare, load_prior
from _r251_native_long_rail import monotone_rail


def join(prior, output, *, key=8, round_number=296):
    xyz, rows, owners = load_prior(prior)
    faces = sorted(CurveSync(key).faces)
    curve = BRepAdaptor_Curve(TopoDS.Edge_s(grid.edges.FindKey(key)))
    paths = []
    for face in faces:
        group = [r for r, o in zip(rows, owners, strict=True) if o + 1 == face]
        chain, _, _ = monotone_rail(xyz, group, key, curve)
        paths.append(chain)
    left, right = paths
    assert len(left) == len(right) == 2 and left != right
    np.testing.assert_array_equal(xyz[left], xyz[right])
    aliases = {b: a for a, b in zip(left, right, strict=True) if a != b}
    result = [[aliases.get(v, v) for v in row] for row in rows]
    assert all(len(set(r)) == len(r) for r in result)
    for a, b in zip(rows, result, strict=True):
        np.testing.assert_array_equal(xyz[a], xyz[b])
    expected = {key: (set(faces), xyz[left])}
    verify(result, xyz, owners, expected)
    print(f'Edge {key}, faces {faces}: {paths} -> {left}; {len(aliases)} coincident aliases; zero new or moved controls')
    export_and_compare(output, prior, round_number, xyz, result, owners, [xyz[r] for r in rows], owners,
                       expected, score_faces=(10, 3, 1, 5, 7, 24, 25), patch_faces=faces, error_face=10)
    path = output / f'hull4-r{round_number}-ngons.fbx'
    for face in range(1, len(grid.faces) + 1):
        old = boundary_incidence(prior, owners, face)
        new = boundary_incidence(path, owners, face)
        if old is None:
            assert new is None
            continue
        remapped = {(aliases.get(a, a), aliases.get(b, b)): uses for (a, b), uses in old.items()}
        assert remapped.keys() == new.keys()
        for edge, uses in remapped.items():
            if uses == new[edge]:
                continue
            assert uses == (0, 0) and new[edge] == (1, 0), (face, edge, uses, new[edge])
            print(f'Face {face}: newly paired boundary segment {edge}')
    print('Verified all 31 boundary incidences')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('prior', type=Path)
    args = parser.parse_args()
    join(args.prior, args.output)
