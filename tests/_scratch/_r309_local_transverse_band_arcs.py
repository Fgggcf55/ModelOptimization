"""Continue the adjoining CAD root density, but place each cut on the transverse band's own isocurve."""
import argparse
from pathlib import Path

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.TopoDS import TopoDS

import _r196_trim_grid as grid
from _r221_sync_curve import CurveSync
from _r230_root_strips import accumulated_turn
from _r251_native_long_rail import monotone_rail
from _r305_repeat_clipped_bands import run


def transverse_stations(xyz, rows, owners, face, rails):
    counts = []
    for rail in rails:
        neighbor, = CurveSync(rail).faces - {face}
        surface, bounds, *_ = grid.faces[neighbor - 1]
        group = [r for r, o in zip(rows, owners) if o + 1 == neighbor]
        curve = BRepAdaptor_Curve(TopoDS.Edge_s(grid.edges.FindKey(rail)))
        chain, _, _ = monotone_rail(xyz, group, rail, curve)
        uv, = grid.C._surface_uv(surface, bounds, [xyz[[chain[0], chain[-1]]]])
        lo, hi = sorted(np.asarray(uv)[:, 0])
        turn = accumulated_turn(surface, bounds, lo, hi).mean()
        counts.append(max(1, int(np.ceil(turn / grid.policy[0]))))
    if counts[0] != counts[1]:
        raise ValueError(f'Adjoining bands require different root counts: {counts}')
    surface, bounds, *_ = grid.faces[face - 1]
    center, lo, hi = grid.C._iso(surface, bounds, 1, .5)
    stops = grid.C._parameters(center, counts[0], lo, hi)
    geometry = surface.Surface().Surface().Copy()
    geometry.ExchangeUV()
    u0, u1, v0, v1 = geometry.Bounds()
    def turn(a, b):
        value = grid.C._clipped_net_angle(geometry, max(a, u0), min(b, u1),
                                          max(bounds[0], v0), min(bounds[1], v1))
        if value is None:
            raise ValueError('Missing CAD control net for the transverse band')
        return value
    for _ in range(7):
        refined = grid.C._net_split(stops, None, None, grid.policy[0], 1, turn)
        if len(refined) == len(stops):
            print(f'Face {face}: {counts[0]} adjoining root intervals, {len(stops)-1} local strips')
            return stops[1:-1]
        stops = refined
    raise ValueError('Transverse control-net turn did not converge')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('prior', type=Path)
    args = parser.parse_args()
    run(args.prior, args.output, round_number=309, targets={5:(14,16), 4:(11,13)},
        axis=1, station_rule=transverse_stations, error_face=5)
