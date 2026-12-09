"""Compare the actual indexed wires of the protected final CAD column against a reference FBX."""
import argparse
from pathlib import Path

import numpy as np

import _r196_trim_grid as grid
from _r220_boundary_strips import edge_uses
from _r230_root_strips import load_prior
from _r310_local_row_parameters import row_layout


def lines(mesh, face):
    xyz, rows, owners = mesh
    group = [r for r, o in zip(rows, owners, strict=True) if o + 1 == face]
    uses = edge_uses(group)
    interior = {(a, b) for a, b in uses if a < b and (b, a) in uses}
    surface, bounds, *_ = grid.faces[face - 1]
    _, (u, _) = row_layout(surface, bounds)
    ids = sorted({v for pair in interior for v in pair})
    uv, = grid.C._surface_uv(surface, bounds, [xyz[ids]])
    keep = {v for v, p in zip(ids, uv, strict=True) if p[0] >= u[-2] - 1e-7}
    return {tuple(sorted((tuple(xyz[a]), tuple(xyz[b])))) for a, b in interior if a in keep and b in keep}


def compare(reference, actual):
    original, now = load_prior(reference), load_prior(actual)
    for face in (24, 25):
        old_edges = lines(original, face)
        new_edges = lines(now, face)
        print(f'Face {face}: final column, {len(old_edges)} original segments; '
              f'removed {len(old_edges-new_edges)}; added {len(new_edges-old_edges)}')
        assert old_edges and old_edges == new_edges


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference', type=Path)
    parser.add_argument('actual', type=Path)
    args = parser.parse_args()
    compare(args.reference, args.actual)
