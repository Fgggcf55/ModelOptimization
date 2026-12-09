"""Apply the CAD dyadic station rule to the nine existing strips of face 2."""
import argparse
from pathlib import Path

import numpy as np
from OCP.TopoDS import TopoDS

import _r196_trim_grid as grid
from _r221_sync_curve import curve_chain
from _r230_root_strips import load_prior, root_stations
from _r235_transfer_strips import run


def experiment(prior, output):
    points, rows, owners = load_prior(prior)
    group = [r for r, owner in zip(rows, owners, strict=True) if owner+1 == 2]
    surface, bounds, *_ = grid.faces[1]
    chain, *_ = curve_chain(points, group, TopoDS.Edge_s(grid.edges.FindKey(5)))
    uv = np.asarray(grid.C._surface_uv(surface, bounds, [points[chain]])[0])
    span = (uv[-1] - uv[0]) / (np.array(bounds[1::2]) - bounds[::2])
    axis = int(np.argmax(np.abs(span)))
    lo, hi = sorted(uv[[0, -1], axis])
    stations = root_stations(surface, bounds, lo, hi, len(group), axis=axis, dyadic=True)[1:-1]
    print(f"Face 2 native axis {axis}, stations", stations.round(6))
    run(prior, output, face=2, rails=(5, 7), axis=axis, stations_from=lambda *_: stations,
        round_number=252, score_faces=(2, 8, 10, 1, 5, 7))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("prior", type=Path)
    args = parser.parse_args()
    experiment(args.prior, args.output)
