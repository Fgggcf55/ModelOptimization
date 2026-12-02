"""What does a second row buy on a band that rolls up at one bound?

    python tests/_scratch/expand23.py [def] [face] [rows ...]

Face 23 is one cell across (nv = 1) because ``_axis_count`` reads three rows
across the band and takes the median: the v = 0 row turns 33 deg over its 1186 mm
while the midline turns under 12, so the median answers 1.  A single quad across
a band that rolls up at one edge is a bilinear patch whose four corners are on
the surface; the surface bulges out of it in the middle of that edge, which is
exactly where the 31.6 mm sits (§100.6 blamed the *along* phase, this says it is
the *across* chord).

This probe rebuilds the face with nv forced to 2, 3, ... and reports triangles
and the same distance distribution ``deviation.py`` uses.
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
FACE = int(sys.argv[2]) if len(sys.argv) > 2 else 23
ROWS = [int(x) for x in sys.argv[3:]] or [1, 2, 3, 4]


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
    surface = surf.Surface().Surface()

    for rows in ROWS:
        trial = {k: v for k, v in counts.items()}
        local = {k: dict(v) for k, v in sides.items()}
        # sides 0 and 1 span the v direction: they carry the across count.
        for k in (0, 1):
            if local[k]["pole"]:
                continue
            local[k]["cells"] = rows
            for key, _ in local[k]["segs"]:
                trial[key] = rows
        samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in trial.items()}
        try:
            pos, tri, normal = C._grid_mesh(surf, bounds, rev, local, samples)
        except Exception as exc:
            print("  rows %d: %s: %s" % (rows, type(exc).__name__, exc))
            continue
        pos = np.asarray(pos, dtype=float)
        A = pos[tri]
        inside = np.concatenate(
            [A.mean(1, keepdims=True), (A + np.roll(A, -1, axis=1)) * 0.5], axis=1
        )
        per = gap(surface, inside.reshape(-1, 3)).reshape(len(tri), -1).max(1)
        area = 0.5 * np.linalg.norm(
            np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]), axis=1
        ).sum() / 1e6
        print("  rows %d: %3d tris  %.3f m2  p50 %6.2f p90 %6.2f p99 %6.2f max %6.2f"
              % (rows, len(tri), area, *np.percentile(per, [50, 90, 99, 100])))


if __name__ == "__main__":
    main()
