"""What do the cells on one axis of a face actually buy?

    python tests/_scratch/expand_face.py [def] [face] [axis] [counts ...]

``expand23.py`` does this for the across direction of one band; §100's density
grading touches every face, and 13/14/18/19 are `1x16` -- one cell across a
direction the surface bends.  This forces the count on one axis and reports
triangles, area and the distance distribution, with the other axis left at
whatever ``_grid_counts`` decided.

axis 0 = sides 2/3, axis 1 = sides 0/1 (``_grid_counts`` splits them that way).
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
AXIS = int(sys.argv[3]) if len(sys.argv) > 3 else 0
COUNTS = [int(x) for x in sys.argv[4:]] or [1, 2, 3, 4]


def gap(surface, points):
    out = np.empty(len(points))
    for i, p in enumerate(points):
        projection = GeomAPI_ProjectPointOnSurf(gp_Pnt(*map(float, p)), surface)
        out[i] = projection.LowerDistance() if projection.NbPoints() else np.inf
    return out


def measure(surf, bounds, rev, local, edges, trial):
    samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in trial.items()}
    pos, tri, normal = C._grid_mesh(surf, bounds, rev, local, samples)
    pos = np.asarray(pos, dtype=float)
    A = pos[tri]
    inside = np.concatenate(
        [A.mean(1, keepdims=True), (A + np.roll(A, -1, axis=1)) * 0.5], axis=1
    )
    per = gap(surf.Surface().Surface(), inside.reshape(-1, 3)).reshape(len(tri), -1).max(1)
    area = 0.5 * np.linalg.norm(
        np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]), axis=1
    ).sum() / 1e6
    return len(tri), area, np.percentile(per, [50, 90, 99, 100])


def main():
    doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
    shape = XCAFDoc_ShapeTool.GetShape_s(label)
    faces, edges = C._faces(shape, tolerant=True)
    counts, _ = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})
    surf, bounds, rev, loops, sides = faces[FACE - 1]
    pair = (2, 3) if AXIS == 0 else (0, 1)
    print("face %d  sides %s  current cells %s"
          % (FACE, [ (k, sides[k]["cells"], sides[k]["pole"]) for k in pair],
             [c for c in (sides[2]["cells"], sides[3]["cells"], sides[0]["cells"], sides[1]["cells"])]))
    for n in COUNTS:
        trial = dict(counts)
        local = {k: dict(v) for k, v in sides.items()}
        set_ok = True
        for k in pair:
            if local[k]["pole"]:
                set_ok = False
                continue
            local[k]["cells"] = n
            for key, _ in local[k]["segs"]:
                trial[key] = n
        if not set_ok:
            print("  n %d: side is a pole, skipped" % n)
        try:
            tris, area, pct = measure(surf, bounds, rev, local, edges, trial)
            print("  n %-3d %4d tris  %.3f m2  p50 %6.2f p90 %6.2f p99 %6.2f max %6.2f"
                  % ((n, tris, area) + tuple(pct)))
        except Exception as exc:
            print("  n %-3d %s: %s" % (n, type(exc).__name__, exc))


if __name__ == "__main__":
    main()
