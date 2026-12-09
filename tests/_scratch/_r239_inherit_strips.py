"""Carry face 7 strip ends across the narrow face 5 in its native V coordinate."""
import argparse
from pathlib import Path

import numpy as np
from OCP.TopoDS import TopoDS

import _r196_trim_grid as grid
from _r220_boundary_strips import edge_uses
from _r221_sync_curve import curve_chain
from _r235_transfer_strips import run


def inherited_stations(points, rows, owners):
    strips = [row for row,o in zip(rows,owners,strict=True) if o==6]
    edge = TopoDS.Edge_s(grid.edges.FindKey(16))
    chain, *_ = curve_chain(points, strips, edge)
    rail = set(chain)
    uses = edge_uses(strips)
    endpoints = sorted({a for (a,b) in uses if a in rail and b not in rail and uses[b,a]})
    assert len(endpoints) + 1 == len(strips)
    uv, = grid.C._surface_uv(*grid.faces[4][:2], [points[endpoints]])
    stations = np.sort(np.asarray(uv)[:,1])
    assert np.all(np.diff(stations)>0)
    print("Native V from face 7 cut endpoints",stations.round(6))
    return stations


def experiment(prior, output):
    run(prior, output, face=5, rails=(16,14), axis=1, stations_from=inherited_stations,
        round_number=239, score_faces=(5,9,7,1,10))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("prior",type=Path)
    args=parser.parse_args()
    experiment(args.prior,args.output)
