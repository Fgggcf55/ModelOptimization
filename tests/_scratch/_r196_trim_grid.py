"""Compare a 12-degree clipped parameter grid with the Hull4 MoI polygons.

From the repository root with Python 3.12, OCP and Shapely 2.1:
    PYTHONPATH=app python tests/_scratch/_r196_trim_grid.py

The grid uses the CAD boundary samples and angular policy; OBJ data is read
only after constructing the candidate. Coordinates in the plot are normalized UV.
"""

import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from forgebridge import cad_cells as C
from forgebridge import cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from shapely import get_parts, union_all
from shapely.geometry import Polygon, box

doc, label = cad_source.read_definition(
    next(Path("tests/runs/hull4/out").glob("*.cad/9.xbf"))
)
faces, edges = C._faces(XCAFDoc_ShapeTool.GetShape_s(label), tolerant=True)
policy = (12.0, 0.0, 35.0)
extra = {}
counts, _ = C._grid_counts(faces, edges, policy, 232492, extra)


def parametric_surface(i):
    surface = faces[i - 1][0]
    if hasattr(surface, "Surface"):
        return surface
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopoDS import TopoDS

    shape = XCAFDoc_ShapeTool.GetShape_s(label)
    ordered = list(C._children(shape, TopAbs_FACE, TopoDS.Face_s))
    return BRepAdaptor_Surface(ordered[i - 1])


def trim_domain(i):
    surf, b, _rev, loops, _ = faces[i - 1]
    chains = []
    for loop in loops:
        chain = []
        for key, reverse in loop:
            points = np.asarray(
                C._edge_samples(edges.FindKey(key), counts[key], extra.get(key))
            )
            if reverse:
                points = points[::-1]
            chain.extend(points[bool(chain) :])
        chains.append(np.array(chain))
    rings = C._surface_uv(parametric_surface(i), b, chains)
    domain = Polygon(rings[0], rings[1:])
    assert domain.is_valid
    return domain


def candidate(i, breakpoints=None, *, domain=None):
    surf, b, *_ = faces[i - 1]
    if domain is None:
        domain = trim_domain(i)
    axes = []
    for axis in (0, 1):
        n = C._axis_count(surf, b, axis, policy, 232492)
        curve, a, z = C._iso(surf, b, axis, 0.5)
        base = C._parameters(curve, n, a, z)
        axes.append(base if breakpoints is None else breakpoints(surf, b, axis, base))
    cells = []
    for u, v in zip(axes[0], axes[0][1:]):
        for s, t in zip(axes[1], axes[1][1:]):
            for piece in get_parts(domain.intersection(box(u, s, v, t))):
                if piece.area > domain.area * 1e-12:
                    assert piece.geom_type == "Polygon" and len(piece.interiors) == 0
                    cells.append(piece)
    print(
        i,
        "grid",
        [len(a) - 1 for a in axes],
        "cells",
        len(cells),
        "coverage",
        union_all(cells).symmetric_difference(domain).area / domain.area,
        flush=True,
    )
    return domain, cells


def inner_segments(rings, b):
    uses = Counter()
    for ring in rings:
        coords = np.round(
            (np.asarray(ring) - np.array(b)[[0, 2]])
            / (np.array(b)[[1, 3]] - np.array(b)[[0, 2]]),
            8,
        )
        for a, z in zip(coords, np.roll(coords, -1, axis=0)):
            if np.linalg.norm(a - z) > 1e-7:
                uses[tuple(sorted((tuple(a), tuple(z))))] += 1
    return np.array([edge for edge, n in uses.items() if n == 2])


def covered(source, target):
    # Length-weighted midpoint samples, checked for position and direction.
    if not len(source):
        return np.nan
    if not len(target):
        return 0.0
    start, end = target.transpose(1, 0, 2)
    delta = end - start
    lens = np.linalg.norm(delta, axis=1)
    direction = delta / lens[:, None]
    hits = total = 0.0
    for a, b in source:
        vector = b - a
        length = np.linalg.norm(vector)
        valid = abs(direction @ (vector / length)) >= np.cos(np.radians(5))
        total += length
        if not valid.any():
            continue
        points = a + (np.arange(100) + 0.5)[:, None] / 100 * vector
        offset = points[:, None, :] - start[valid]
        along = np.clip((offset * direction[valid]).sum(axis=2), 0, lens[valid])
        distance = np.linalg.norm(offset - along[:, :, None] * direction[valid], axis=2)
        hits += length * np.mean(distance.min(axis=1) <= 0.01)
    return hits / total


def measure(i, domain, cells):
    from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
    from OCP.gp import gp_Pnt
    from shapely import constrained_delaunay_triangles

    surf, _b, *_ = faces[i - 1]
    rings = [np.asarray(c.exterior.coords)[:-1] for c in cells]
    before = {tuple(x) for x in np.round(domain.exterior.coords, 8)}
    from shapely.geometry import Point

    after = {
        tuple(x)
        for ring in rings
        for x in np.round(ring, 8)
        if domain.boundary.distance(Point(x)) < 2e-8
    }
    area = worst = 0.0
    for c in cells:
        for tri in get_parts(constrained_delaunay_triangles(c)):
            xyz = np.array(
                [
                    surf.Value(float(u), float(v)).Coord()
                    for u, v in list(tri.exterior.coords)[:3]
                ]
            )
            area += np.linalg.norm(np.cross(xyz[1] - xyz[0], xyz[2] - xyz[0])) / 2e6
            for pt in [xyz.mean(0), *((xyz + np.roll(xyz, -1, axis=0)) / 2)]:
                pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*pt), surf.Surface().Surface())
                assert pr.NbPoints()
                worst = max(worst, pr.LowerDistance())
    print(
        i,
        "extra boundary vertices",
        len(after - before),
        "area m2",
        area,
        "sample max mm",
        worst,
    )
    return rings


def reference(i):
    from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
    from OCP.gp import gp_Pnt

    directory = Path("tests/_oracle")
    owner = json.loads((directory / "moi_owner.json").read_text())["owner"]
    vertices = []
    polys = []
    for line in (directory / "hull4_moi.obj").read_text().splitlines():
        if line.startswith("v "):
            x, y, z = map(float, line.split()[1:4])
            vertices.append((x, -z, y))
        elif line.startswith("f "):
            polys.append([int(k.split("/")[0]) - 1 for k in line.split()[1:]])
    surf, b, *_ = faces[i - 1]
    surf = parametric_surface(i)
    rings = [p for p, o in zip(polys, owner, strict=True) if o == i - 1]
    uv = {}
    for k in {k for r in rings for k in r}:
        pr = GeomAPI_ProjectPointOnSurf(
            gp_Pnt(*vertices[k]), surf.Surface().Surface(), *b
        )
        assert pr.NbPoints()
        uv[k] = pr.LowerDistanceParameters()
    return [np.array([uv[k] for k in r]) for r in rings]


if __name__ == "__main__":
    result = {}
    for i in (24, 25):
        domain, cells = candidate(i)
        proposed = measure(i, domain, cells)
        ref = reference(i)
        b = faces[i - 1][1]
        left, right = (inner_segments(rows, b) for rows in (ref, proposed))
        print(
            i,
            "interior wire coverage reference->candidate / candidate->reference",
            covered(left, right),
            covered(right, left),
        )
        result[str(i)] = {
            "reference": [r.tolist() for r in ref],
            "candidate": [r.tolist() for r in proposed],
        }
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(json.dumps(result))
