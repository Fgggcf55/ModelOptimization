"""Prototype: pave a trim face as one row of columns placed by sag bisection.

Round 141 measured MoI's columns on face 21: dyadic in the parameter (1/8 where the
surface is flat, down to 1/128 in the tight part) plus the trim crossings.  Our trim
path places no columns at all -- it lets BRepMesh fill the middle, so the columns pile
up where the rim happens to be dense and one triangle spans the rest.

This builds the layout MoI's rule implies, per face, outside the product code:

1. split the u span by halving until every cell's mid-row chord sags less than the
   tolerance (the same bisection the MoI cells come from);
2. for each column, take the bottom and top boundary chains' samples that fall in
   the cell, close the polygon and fan it (the strip's row construction).

It reports the triangle count and writes the same UV panel the diff tool writes, so
the result can be compared with MoI before anything is wired into `_trim_mesh`.

    python tests/_scratch/_trim_columns.py [def] [face] [angle]
"""
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.XCAFDoc import XCAFDoc_ShapeTool

from forgebridge import cad_cells as C, cad_source

DEF = int(sys.argv[1]) if len(sys.argv) > 1 else 9
FACE = int(sys.argv[2] if len(sys.argv) > 2 else 21)
ANGLE = float(sys.argv[3] if len(sys.argv) > 3 else 12.0)
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")


def side_chains(surf, bounds, loops, samples, classes):
    """The boundary split by side: {side: uv chain}, sides 2/3 run along u."""
    groups = {}
    for loop in loops:
        for key, reverse in loop:
            points = samples.get(key)
            if points is None:
                continue
            groups.setdefault(classes.get(key), []).append(
                points[::-1] if reverse else points)
    chains = {}
    for side, parts in groups.items():
        if side is None:
            continue
        chain = np.vstack([parts[0]] + [part[1:] for part in parts[1:]])
        uv = np.asarray(C._surface_uv(surf, bounds, [chain])[0], float)
        chains[side] = uv[np.argsort(uv[:, 0])]
    return chains


def columns_by_sag(surf, bounds, v_mid, tolerance, limit=512):
    (u0, u1), (v0, v1) = np.reshape(bounds, (2, 2))

    def sag(a, b):
        samples = [surf.Value(float(u), float(v_mid)).Coord() for u in np.linspace(a, b, 9)]
        p0, p1 = np.asarray(samples[0]), np.asarray(samples[-1])
        direction = p1 - p0
        length = float(np.linalg.norm(direction))
        if length <= 1e-12:
            return 0.0
        return max(float(np.linalg.norm((np.asarray(p) - p0)
                                        - np.dot(np.asarray(p) - p0, direction) / length
                                        * (direction / length)))
                   for p in samples[1:-1])

    columns = [u0, u1]
    pending = [(u0, u1)]
    while pending and len(columns) < limit:
        a, b = pending.pop()
        if sag(a, b) <= tolerance:
            continue
        middle = 0.5 * (a + b)
        columns.append(middle)
        pending += [(a, middle), (middle, b)]
    return np.array(sorted(columns))


def pave(bounds, chains, columns):
    """Fan one polygon per column cell, corners from the two u-running chains."""
    if 2 not in chains or 3 not in chains:
        raise SystemExit("face has no pair of u-running sides: %s" % sorted(chains))
    bottom, top = chains[2], chains[3]
    points, index, triangles = [], {}, []

    def add(u, v):
        key = (round(float(u), 9), round(float(v), 9))
        if key not in index:
            index[key] = len(points)
            points.append((float(u), float(v)))
        return index[key]

    for low, high in zip(columns[:-1], columns[1:]):
        cell = []
        for u, v in bottom[(bottom[:, 0] >= low - 1e-9) & (bottom[:, 0] <= high + 1e-9)]:
            cell.append(add(u, v))
        for u, v in top[(top[:, 0] >= low - 1e-9) & (top[:, 0] <= high + 1e-9)][::-1]:
            cell.append(add(u, v))
        if len(cell) < 3:
            continue
        for k in range(1, len(cell) - 1):
            triangles.append((cell[0], cell[k], cell[k + 1]))
    return np.asarray(points, float), np.asarray(triangles, np.int64)


_, label = cad_source.read_definition(STORE / ("%d.xbf" % DEF))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
classes = {}
faces, edges = C._faces(shape, tolerant=True, classes=classes)
runs = {}
extras = {}
counts, estimate = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, extras)
samples = {k: C._edge_samples(edges.FindKey(k), n, extras.get(k)) for k, n in counts.items()}

surf, bounds, reverse, loops, sides = faces[FACE - 1]
(u0, u1), (v0, v1) = np.reshape(bounds, (2, 2))
rim = sum(float(np.linalg.norm(np.roll(s, -1, axis=0) - s, axis=1).sum())
          for s in [samples[k] for k in counts])
chord = rim / max(sum(len(samples[k]) for k in counts), 1)
for factor in (1.0, 2.0, 4.0):
    tolerance = C._TRIM_SAG * C._sag_scale(ANGLE) * chord * factor
    cols = columns_by_sag(surf, bounds, 0.5 * (v0 + v1), tolerance)
    uv, tri = pave(bounds, side_chains(surf, bounds, loops, samples, classes.get(FACE - 1) or {}), cols)
    print("factor %.1f: tol %7.2f mm  columns %3d  points %4d  triangles %4d (MoI 41 / 18 cols)"
          % (factor, tolerance, len(cols), len(uv), len(tri)))
