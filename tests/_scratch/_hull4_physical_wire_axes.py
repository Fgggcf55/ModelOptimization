"""Score actual CAD-space wires by the source edge's normalized surface direction."""
import argparse
import json
from pathlib import Path

import numpy as np

import _r196_trim_grid as grid
from _hull4_physical_wire import ORACLE, read, sample, segments
from _r230_root_strips import load_prior


def axis_groups(face, edges):
    surface = grid.parametric_surface(face)
    bounds = grid.faces[face - 1][1]
    uv = np.asarray(grid.C._surface_uv(surface, bounds, edges))
    spans = np.diff(np.asarray(bounds).reshape(2, 2)).ravel()
    delta = np.abs(uv[:, 1] - uv[:, 0]) / spans
    # The orientation classes describe the source only; the existing 5-degree
    # world-space direction test is still applied against all target wires.
    by_u = delta[:, 0] <= .1 * delta[:, 1]
    by_v = ~by_u & (delta[:, 1] <= .1 * delta[:, 0])
    return {'constant-U': by_u, 'constant-V': by_v, 'oblique': ~(by_u | by_v)}


def report(path, faces):
    xyz, rows, owners = load_prior(path)
    ref, rings = read(ORACLE / 'hull4_moi.obj')
    ref = ref[:, [0, 2, 1]] * [1, -1, 1]
    labels = json.loads((ORACLE / 'moi_owner.json').read_text())['owner']
    for face in faces:
        moi = segments(ref, rings, labels, face)
        fbx = segments(xyz, rows, owners, face)
        for name, source, target in (('MoI -> FBX', moi, fbx), ('FBX -> MoI', fbx, moi)):
            if not len(source):
                print(f'Face {face} {name}: no source inner wires')
                continue
            for direction, mask in axis_groups(face, source).items():
                hits, length = sample(source[mask], target, np.array([1., 5.]))
                if length:
                    a, b = 100 * hits / length
                    print(f'Face {face} {name} {direction}: {mask.sum()} segments, {length:.2f} mm, '
                          f'1 / 5 mm coverage {a:.2f}% / {b:.2f}%')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('fbx', type=Path)
    parser.add_argument('faces', nargs='+', type=int, choices=range(1, len(grid.faces) + 1))
    args = parser.parse_args()
    report(args.fbx, args.faces)
