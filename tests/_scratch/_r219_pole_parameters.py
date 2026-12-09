"""Place accepted dividers at their native parameter fractions in a rectangular pole column."""
import argparse
from functools import partial
from pathlib import Path

import numpy as np
from OCP.GCPnts import GCPnts_AbscissaPoint
from shapely import transform, union_all
from shapely.geometry import box

import _r196_trim_grid as grid
from _r208_pole_spacing import pole_weights
from _r212_edge_density import experiment
from _r213_discrete_edge_intervals import intersected_intervals
from _r217_sparse_rail import sparse_rail_rule
from _r218_pole_loop_start import start_at_pole


def place_dividers(cells, trim, columns):
    for axis, start, stop, rails in columns:
        limits = list(trim.bounds)
        limits[2 * axis:2 * axis + 2] = [start, stop]
        column = box(limits[0], limits[2], limits[1], limits[3])
        # This experiment only slides internal lines between two straight UV rails.
        if column.difference(trim.domain).area > column.area * 1e-10:
            continue
        curve, _, _ = grid.C._iso(trim.surface, trim.bounds, axis, 0.5)
        length = GCPnts_AbscissaPoint.Length_s(curve, start, stop)
        tol = (stop - start) * 1e-9
        dividers = set()
        for cell in cells:
            low, high = cell.bounds[axis], cell.bounds[axis + 2]
            if low >= start - tol and high <= stop + tol:
                dividers.update(x for x in (low, high) if start + tol < x < stop - tol)
        # R218 recursively halved arc length. Retain each fraction and apply it
        # to the parameter span, keeping the main grid and native rail anchors.
        anchors = np.unique(np.concatenate([samples for samples, _ in rails]))
        moves = {}
        for old in sorted(dividers):
            fraction = GCPnts_AbscissaPoint.Length_s(curve, start, old) / length
            new = start + (stop - start) * fraction
            if np.any((anchors >= min(old, new) - tol) & (anchors <= max(old, new) + tol)):
                continue
            moves[old] = new

        def reposition(coords):
            adjusted = coords.copy()
            for old, new in moves.items():
                adjusted[np.abs(coords[:, axis] - old) < tol, axis] = new
            return adjusted

        cells = [transform(cell, reposition) for cell in cells]
        print(f"Axis {axis} moved dividers:", [(round(a, 6), round(b, 6)) for a, b in moves.items()])
    assert all(cell.is_valid for cell in cells)
    area = trim.domain.area
    assert union_all(cells).symmetric_difference(trim.domain).area < area * 1e-10
    assert abs(sum(cell.area for cell in cells) - area) < area * 1e-10
    return cells


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    experiment(parser.parse_args().output, round_number=219,
               count_intervals=intersected_intervals, interpolate_spacing=True,
               base_weights=partial(pole_weights, use_opposite_edge=True),
               merge_rule=sparse_rail_rule, order_merged=start_at_pole, place_cells=place_dividers)
