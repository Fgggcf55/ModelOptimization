"""The cheapest (u, v) grid on one face that still sits on the surface.

    python tests/_scratch/face_grid.py [def] [face] [umax] [vmax]

13/14/18/19 ship as 1x16: the 886 mm base direction -- the one the band rolls
across -- gets a single cell, and the 1.4 m straight direction gets sixteen.
``expand_face`` fixes one axis at whatever the settle chose, which cannot see
that the sixteen are wasted: on this band the arc equals the chord (1412 vs 1412
mm), so the split buys nothing and the sag comes wholly from the undivided side.

So sweep both, and print the triangle count next to the deviation.  MoI's own
answer for these four is 17-19 triangles at 0.42 mm.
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
FACE = int(sys.argv[2]) if len(sys.argv) > 2 else 13
UMAX = int(sys.argv[3]) if len(sys.argv) > 3 else 5
VMAX = int(sys.argv[4]) if len(sys.argv) > 4 else 5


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
    counts, _ = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})
    surf, bounds, rev, loops, sides = faces[FACE - 1]

    for nv in range(1, VMAX + 1):
        for nu in range(1, UMAX + 1):
            trial = dict(counts)
            local = {k: dict(v) for k, v in sides.items()}
            for pair, n in (((2, 3), nu), ((0, 1), nv)):
                for k in pair:
                    # A pole side collapses to one point, so its count is moot;
                    # the opposite side of the pair still carries the grid.
                    if local[k]["pole"]:
                        continue
                    local[k]["cells"] = n
                    for key, _ in local[k]["segs"]:
                        trial[key] = n
            samples = {k: C._edge_samples(edges.FindKey(k), n, None)
                       for k, n in trial.items()}
            try:
                pos, tri, _ = C._grid_mesh(surf, bounds, rev, local, samples)
            except Exception as exc:
                print("  u%-2d v%-2d %s: %s" % (nu, nv, type(exc).__name__, exc))
                continue
            pos = np.asarray(pos, dtype=float)
            A = pos[tri]
            probes = np.concatenate(
                [A.mean(1, keepdims=True), (A + np.roll(A, -1, axis=1)) * 0.5], axis=1
            )
            per = gap(surf.Surface().Surface(), probes.reshape(-1, 3)).reshape(len(tri), -1).max(1)
            area = 0.5 * np.linalg.norm(
                np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]), axis=1
            ).sum() / 1e6
            print("  u%-2d v%-2d %4d tris  %.3f m2  p50 %6.2f p90 %6.2f max %7.2f"
                  % ((nu, nv, len(tri), area) + tuple(np.percentile(per, [50, 90, 100]))))


if __name__ == "__main__":
    main()
