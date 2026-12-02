"""Which grid cell carries a face's worst distance, and why.

    python tests/_scratch/cell_sag.py [def] [face ...]

The part-wide deviation is an average over triangles; the tail it leaves on faces
23/27 and 26/28 is a handful of cells, so the question is per cell: how wide is
it, how far do its two triangles sit from the surface, and does the surface bend
*inside* the cell (a knuckle crossed by the grid) or steadily across it (the whole
direction too coarse).

The probes are the same ones ``deviation.py`` uses: a triangle's centroid and its
three edge midpoints, each measured to the face it belongs to.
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
WANT = [int(x) for x in sys.argv[2:]] or [23, 26]


def gap(points, surface):
    out = np.empty(len(points))
    for i, p in enumerate(points):
        projection = GeomAPI_ProjectPointOnSurf(gp_Pnt(*map(float, p)), surface)
        out[i] = projection.LowerDistance() if projection.NbPoints() else np.inf
    return out


def main():
    doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
    shape = XCAFDoc_ShapeTool.GetShape_s(label)
    faces, edges = C._faces(shape, tolerant=True)
    counts, _ = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})
    samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}

    for fi in WANT:
        surf, bounds, rev, loops, sides = faces[fi - 1]
        surface = surf.Surface().Surface()
        pos, tri, normal = C._grid_mesh(surf, bounds, rev, sides, samples)
        pos = np.asarray(pos, dtype=float)
        rows, cols = sides[0]["cells"], sides[2]["cells"]
        pairs = len(tri) // 2
        print("\nface %d: %d x %d cells, %d triangles" % (fi, rows, cols, len(tri)))
        if pairs * 2 != len(tri):
            print("  unpaired triangles (%d), per-cell grouping is ambiguous" % (len(tri) - pairs * 2))

        A = pos[tri]
        probes = np.concatenate(
            [A.mean(1, keepdims=True), (A + np.roll(A, -1, axis=1)) * 0.5], axis=1
        )
        d = gap(probes.reshape(-1, 3), surface).reshape(len(tri), 4)
        per = d.max(1)
        area = 0.5 * np.linalg.norm(
            np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]), axis=1
        )
        cell = np.maximum.reduceat(per, np.arange(0, len(tri), 2))
        cell_area = np.add.reduceat(area, np.arange(0, len(tri), 2))
        edge = np.linalg.norm(np.roll(A, -1, axis=1) - A, axis=2)
        cell_edge = np.maximum.reduceat(edge.max(1), np.arange(0, len(tri), 2))
        print("  cell deviation mm: p50 %.2f p90 %.2f max %.2f"
              % tuple(np.percentile(cell, [50, 90, 100])))

        # How much of the deviation is interior: compare a cell's worst probe
        # against its worst corner (a corner is always on the surface).
        order = np.argsort(-cell)[:6]
        print("  worst cells (row, col) / triangle edge max / sag mm:")
        for c in order:
            r, k = divmod(int(c), cols)
            print("    r%02d c%02d  edge %5.0f mm  sag %6.2f  area %.3f m2" %
                  (r, k, cell_edge[c], cell[c], cell_area[c] / 1e6))

        # Bending inside the cell: follow the surface along each direction across
        # the worst cell and measure the mid-sample's distance from its chord.
        c = int(order[0])
        r, k = divmod(c, cols)
        print("  cell r%02d c%02d: does the surface bend inside it?" % (r, k))
        for axis, name in ((0, "u"), (1, "v")):
            uv0 = np.array([0.0, 0.0])
            # cell corners in parameter space come from the two corner columns
            cell_tris = tri[2 * c:2 * c + 2]
            pts = pos[cell_tris.ravel()]
            # rebuild the cell's uv box from its own corners
            uvs = np.asarray(C._surface_uv(surf, bounds, [np.unique(np.round(pts, 6), axis=0)])[0],
                             dtype=float)
            lo, hi = uvs.min(0), uvs.max(0)
            t = np.linspace(0.0, 1.0, 9)
            line = np.column_stack([
                np.full_like(t, (lo[0] + hi[0]) * 0.5),
                np.full_like(t, (lo[1] + hi[1]) * 0.5),
            ])
            line[:, axis] = lo[axis] + (hi[axis] - lo[axis]) * t
            real, _ = C._surface_points(surf, line[:, 0], line[:, 1], rev)
            real = np.asarray(real, dtype=float)
            chord = np.linalg.norm(real[-1] - real[0])
            step = (real[-1] - real[0]) / max(chord, 1e-12)
            off = real - real[0]
            along = np.clip(off @ step, 0.0, chord)
            bow = np.linalg.norm(off - along[:, None] * step, axis=1)
            print("    %s span %6.0f mm, mid bow %6.2f mm, max bow %6.2f mm"
                  % (name, chord, bow[len(bow) // 2], bow.max()))


if __name__ == "__main__":
    main()
