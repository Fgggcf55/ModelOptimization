"""How square are the cells we ship, face by face, and how far off the surface?

    python tests/_scratch/cell_aspect.py [def] [angle]

A tensor grid cannot move its cells the way paving does, so the one thing it can
still get wrong on its own is the *shape* of the cell: a cell 899 mm long and 83
mm wide is eleven times longer than it is wide, and its middle is a bilinear
patch of four corners whose only support is its short side.  MoI's paving keeps
its cells near square (linear edge ratio 0.70-1.32 on every face but three,
§95.7), which is why a band one cell wide is not a shape MoI ever produces.

So: per grid face, the two median cell extents, their ratio, and the distance of
the cell's own probes -- the same centroid + three edge midpoints the product is
graded on.  Trim faces are skipped: they are BRepMesh's, not the grid's.
"""
import sys

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np
from pathlib import Path

from forgebridge import cad_cells as C, cad_source
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.gp import gp_Pnt

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0


def gap(surface, points):
    out = np.empty(len(points))
    for i, p in enumerate(points):
        projection = GeomAPI_ProjectPointOnSurf(gp_Pnt(*map(float, p)), surface)
        out[i] = projection.LowerDistance() if projection.NbPoints() else np.inf
    return out


def main():
    doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
    shape = XCAFDoc_ShapeTool.GetShape_s(label)
    faces, edges = C._faces(shape, tolerant=True)
    counts, _ = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, {})
    samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}

    print("face  grid     cells   tris   long   short  ratio     p50    p90    max")
    for fi, (surf, bounds, rev, loops, sides) in enumerate(faces, 1):
        if not sides:
            continue
        pos, tri, _ = C._grid_mesh(surf, bounds, rev, sides, samples)
        pos = np.asarray(pos, dtype=float)
        rows, cols = sides[0]["cells"], sides[2]["cells"]
        surface = surf.Surface().Surface()
        A = pos[tri]
        probes = np.concatenate(
            [A.mean(1, keepdims=True), (A + np.roll(A, -1, axis=1)) * 0.5], axis=1
        )
        d = gap(surface, probes.reshape(-1, 3)).reshape(len(tri), 4)
        per = d.max(1)
        pairs = len(tri) // 2
        cell = np.maximum.reduceat(per, np.arange(0, 2 * pairs, 2))
        longs, shorts = [], []
        for c in range(pairs):
            pts = np.unique(np.round(pos[tri[2 * c:2 * c + 2].ravel()], 6), axis=0)
            if len(pts) < 4:
                continue
            e = np.sort(np.linalg.norm(np.roll(pts, -1, axis=0) - pts, axis=1))
            shorts.append(float(e[:2].mean()))
            longs.append(float(e[2:].mean()))
        if not longs:
            continue
        long_side = float(np.median(longs))
        short_side = float(np.median(shorts))
        print("%4d  %3dx%-3d %6d %6d %6.0f %6.0f %6.2f  %6.2f %6.2f %6.2f"
              % (fi, rows, cols, pairs, len(tri), long_side, short_side,
                 long_side / max(short_side, 1e-9),
                 np.percentile(cell, 50), np.percentile(cell, 90), cell.max()))


if __name__ == "__main__":
    main()
