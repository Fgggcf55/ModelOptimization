"""Use the two CAD rail sample densities to rank splits in a pole-adjacent column."""
import argparse
from pathlib import Path

import numpy as np

import _r196_trim_grid as grid
from _r201_seams import TARGET, run
from _r206_local_turn import local_turn
from _r208_pole_spacing import pole_weights
from _r210_native_refinement import NativeTrim


def pole_columns(face, trim):
    surface, bounds, _, loops, _ = grid.faces[face - 1]
    limits = (bounds[:2], bounds[2:])
    coarse = min(grid.C._axis_count(surface, bounds, axis, grid.policy, 232492)
                 for axis in (0, 1))
    # Each rail must be a continuous CAD edge spanning the end column.
    edges = []
    for loop in loops:
        for key, _ in loop:
            xyz = grid.C._edge_samples(grid.edges.FindKey(key), grid.counts[key], grid.extra.get(key))
            edges.append(trim.edge_uv(key, xyz))
    columns = []
    for axis, (lo, hi) in enumerate(limits):
        cross = 1 - axis
        curve, a, b = grid.C._iso(surface, bounds, axis, 0.5)
        breaks = grid.C._parameters(curve, coarse, a, b)
        for end, neighbor in ((lo, breaks[1]), (hi, breaks[-2])):
            line = [(end, t) if axis == 0 else (t, end) for t in np.linspace(*limits[cross], 5)]
            xyz = np.array([surface.Value(*point).Coord() for point in line])
            if np.max(np.linalg.norm(xyz - xyz[0], axis=1)) >= 1e-6:
                continue
            start, stop = sorted((end, neighbor))
            rails = []
            for side in limits[cross]:
                for edge in edges:
                    if not np.allclose(edge[:, cross], side, rtol=0, atol=1e-7):
                        continue
                    samples = edge[:, axis]
                    if samples[-1] < samples[0]:
                        samples = samples[::-1]
                    if (np.all(np.diff(samples) > 0) and samples[0] <= start + 1e-7
                            and samples[-1] >= stop - 1e-7):
                        rails.append((samples, np.arange(len(samples))))
                        break
            if len(rails) == 2:
                columns.append((axis, start, stop, rails))
                print(face, "pole column", (start, stop), "CAD rail intervals",
                      [len(samples) - 1 for samples, _ in rails])
    assert columns, "No collapsed side with two sampled CAD rails"
    return columns


def edge_densities(face, trim, *, count_intervals=None, interpolate_spacing=False, adjust_span=None,
                   base_weights=pole_weights, columns=None):
    surface, bounds, *_ = grid.faces[face - 1]
    limits = (bounds[:2], bounds[2:])
    if columns is None:
        columns = pole_columns(face, trim)
    base_weight = base_weights(surface, bounds)

    def weights(cell):
        result = base_weight(cell)
        box = cell.bounds
        for axis, start, stop, rails in columns:
            low, high = box[axis], box[axis + 2]
            if low < start - 1e-8 or high > stop + 1e-8:
                continue
            # Fractional rail indices measure how many existing CAD edge
            # intervals this cell spans, even when a corner is between samples.
            spans = []
            for side, (samples, indices) in zip(limits[1 - axis], rails, strict=True):
                if count_intervals is None:
                    left, right = np.interp([low, high], samples, indices)
                    spans.append(right - left)
                else:
                    span = count_intervals(samples, low, high)
                    if adjust_span is not None:
                        left, right = np.interp([low, high], samples, indices)
                        span = adjust_span(surface, box, axis, side, span, right - left)
                    spans.append(span)
            cross = 1 - axis
            station = (box[cross] + box[cross + 2]) / 2
            if interpolate_spacing:
                # Each side spans the same parameter width. Its relative pitch
                # is that width divided by its interval count. The common
                # width cancels when converting the blended pitch back to count.
                density = 1.0 / np.interp(station, limits[cross], 1.0 / np.asarray(spans))
            else:
                density = np.interp(station, limits[cross], spans)
            result[axis] *= max(1.0, density)
        return result

    return weights


def experiment(folder, *, round_number=212, count_intervals=None, interpolate_spacing=False, adjust_span=None,
               base_weights=pole_weights, merge_rule=None, order_merged=None, place_cells=None, layout_change=None):
    trims = {face: NativeTrim(face) for face in TARGET}

    def build(face):
        trim = trims[face]
        columns = pole_columns(face, trim)
        density = edge_densities(face, trim, count_intervals=count_intervals,
                                 interpolate_spacing=interpolate_spacing, adjust_span=adjust_span,
                                 base_weights=base_weights, columns=columns)
        cells = local_turn(face, center_budget=True, direction_weights=lambda surface, bounds: density,
                           native_trim=trim, probe_boundaries=True,
                           redundant_split=merge_rule(trim, columns) if merge_rule else None, order_merged=order_merged)
        return place_cells(cells, trim, columns) if place_cells else cells

    return run(folder, round_number=round_number, cell_builder=build, pole_trims=trims, layout_change=layout_change)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    experiment(parser.parse_args().output)
