"""Anchor strip quads to the diagonal with the smaller sampled CAD chord error."""
import argparse
from pathlib import Path

import numpy as np
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.gp import gp_Pnt

import _r196_trim_grid as grid
from _r220_boundary_strips import rebuild
from _r221_sync_curve import run


def order_quad(face, row, points):
    adaptor, bounds, *_ = grid.faces[face - 1]
    surface = adaptor.Surface().Surface()
    errors = []
    for start in (0, 1):
        a, b = points[row[start]], points[row[start + 2]]
        distances = []
        for fraction in (.25, .5, .75):
            chord = a + fraction * (b - a)
            projection = GeomAPI_ProjectPointOnSurf(gp_Pnt(*chord), surface, *bounds)
            assert projection.NbPoints()
            distances.append(projection.LowerDistance())
        errors.append(max(distances))
    selected = int(np.argmin(errors))
    print(f"Face {face} quad {list(map(int, row))}, diagonal errors mm {np.round(errors, 4)}, start {selected}")
    return np.roll(row, -selected)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("prior", type=Path)
    args = parser.parse_args()
    actual, owners = run(args.output, args.prior, round_number=223, rebuild_face=(10, rebuild), order_quad=order_quad)
    from _r223_moi_deviation import compare_reference
    compare_reference(10, args.output / "hull4-r223-ngons.fbx", actual, owners, args.output / "hull4-r223-error.png")
