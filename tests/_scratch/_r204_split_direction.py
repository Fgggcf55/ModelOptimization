"""Change the divider direction of two complete cells when their CAD span is wider than tall."""
import argparse
from collections import defaultdict, Counter
from pathlib import Path

import numpy as np
from shapely.geometry import Polygon, box, Point
from shapely.ops import polygonize
from shapely import union_all

import _r196_trim_grid as grid
from _r201_seams import run


def change_direction(face):
    domain, original = grid.candidate(face)
    surf, bounds, *_ = grid.faces[face-1]
    along_u, a, b = grid.C._iso(surf, bounds, 0, 0.5)
    # Use true bounding-grid cells only. A rectangular-looking sliver can still
    # end on a trim; keep the corresponding cell and all its boundary samples.
    cells = list(original)
    columns = defaultdict(list)
    ugrid = grid.C._parameters(along_u, grid.C._axis_count(surf, bounds, 0, grid.policy, 232492), a, b)
    along_v, a, b = grid.C._iso(surf, bounds, 1, 0.5)
    vgrid = grid.C._parameters(along_v, grid.C._axis_count(surf, bounds, 1, grid.policy, 232492), a, b)
    full_boxes = {(u, v, w, t) for u, w in zip(ugrid, ugrid[1:])
                  for v, t in zip(vgrid, vgrid[1:])}
    for i, poly in enumerate(original):
        u, v, w, t = poly.bounds
        if poly.bounds in full_boxes and poly.equals(box(u, v, w, t)) and len(poly.exterior.coords)==5:
            columns[u,w].append((v,t,i))
    replaced = 0
    for (u,w), rows in columns.items():
        rows.sort()
        j = 0
        while j+1 < len(rows):
            lo, join, first = rows[j]
            start, hi, second = rows[j+1]
            j += 1
            if join != start:
                continue
            xyz = lambda x,y: np.array(surf.Value(x,y).Coord())
            width = np.linalg.norm(xyz(w,join) - xyz(u,join))
            middle = grid.C._parameters(along_u, 2, u, w)[1]
            height = np.linalg.norm(xyz(middle,hi) - xyz(middle,lo))
            if width <= height:
                continue
            # Preserve the intermediate UV vertex on either side of the pair
            # for neighboring cells that still use the horizontal split.
            cells[first] = Polygon([(u,lo),(middle,lo),(middle,hi),(u,hi),(u,join)])
            cells[second] = Polygon([(middle,lo),(w,lo),(w,join),(w,hi),(middle,hi)])
            replaced += 1
            j += 1
    # Node the horizontal interfaces receiving the new mid-column endpoints.
    result = list(polygonize(union_all([p.boundary for p in cells])))
    assert len(result) == len(original) and replaced > 0
    assert union_all(result).symmetric_difference(domain).area < 1e-10 * domain.area
    edges = Counter()
    for p in result:
        coords = list(p.exterior.coords)
        edges.update(tuple(sorted((a,b))) for a,b in zip(coords, coords[1:]) if a != b)
    for (a,b), count in edges.items():
        midpoint = Point((np.array(a)+b)/2)
        if domain.boundary.distance(midpoint) > 1e-9:
            assert count == 2, (a,b,count)
    print(face, "reoriented dividers", replaced, "polygons", len(result))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    run(parser.parse_args().output, round_number=204, cell_builder=change_direction)
