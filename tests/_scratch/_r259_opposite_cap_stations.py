"""Transfer the face 26 CAD station rule and verify the complete face 26/28 seam."""
import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.TopoDS import TopoDS

import _r196_trim_grid as grid
from _r201_seams import verify
from _r220_boundary_strips import boundary
from _r230_root_strips import load_prior
from _r257_cap_stations import run
from _r258_regular_cap_roots import regular_roots


def check_shared_cap_edge(path):
    xyz, rows, owners = load_prior(path)
    rims = [boundary([r for r,o in zip(rows,owners,strict=True) if o+1==f]) for f in (26,28)]
    common = rims[0].intersection((b,a) for a,b in rims[1])
    assert not rims[0].intersection(rims[1])
    adjacent = defaultdict(list)
    for a,b in common:
        adjacent[a].append(b)
        adjacent[b].append(a)
    assert max(map(len,adjacent.values())) == 2
    ends = [v for v,vs in adjacent.items() if len(vs)==1]
    assert len(ends) == 2
    curve = BRepAdaptor_Curve(TopoDS.Edge_s(grid.edges.FindKey(98)))
    expected = [np.asarray(curve.Value(t).Coord()) for t in (curve.FirstParameter(),curve.LastParameter())]
    ends.sort(key=lambda v: np.linalg.norm(xyz[v] - expected[0]))
    residual = np.linalg.norm(xyz[ends] - expected,axis=1)
    assert max(residual) < .001, residual
    chain = [ends[0]]
    while chain[-1] != ends[-1]:
        nxt, = [n for n in adjacent[chain[-1]] if n not in chain]
        chain.append(nxt)
    assert len(chain)-1 == len(common)
    verify(rows,xyz,owners,{98:({26,28},xyz[chain])})
    print("CAD edge 98 endpoint gaps mm",residual.round(7))
    return len(common)


def experiment(prior, output):
    before = check_shared_cap_edge(prior)
    run(prior, output, face=28, round_number=259, station_rule=regular_roots)
    after = check_shared_cap_edge(output / "hull4-r259-ngons.fbx")
    assert after == before, (before, after)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("prior", type=Path)
    args = parser.parse_args()
    experiment(args.prior,args.output)
