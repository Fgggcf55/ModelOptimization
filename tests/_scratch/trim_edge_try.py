"""What does subdividing a trim-only edge buy, and what does it cost?

    python tests/_scratch/trim_edge_try.py [def] [edge] [n ...] [--faces 24 25]

``trim_edge_sag.py`` finds the edges only trim faces touch.  Their count comes
from ``_curve_count``, which budgets *turning*: Hull4's edge 82 runs 3388.9 mm and
turns 8.6 deg, so it asks for one cell and the trim boundary across it is a single
chord 64 mm off the curve -- that is the part's 63.57 mm max, and MoI's own mesh
of the same face stops at 13.77.

This forces that edge's count to 2, 3, 4, ... and rebuilds the faces that use it,
reporting triangles and the same distance probes ``deviation.py`` uses.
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
args = [a for a in sys.argv[1:]]
WANT_FACES = []
if "--faces" in args:
    at = args.index("--faces")
    WANT_FACES = [int(x) for x in args[at + 1:]]
    args = args[:at]
IDENT = int(args[0]) if args else 9
EDGE = int(args[1]) if len(args) > 1 else 82
TRIALS = [int(x) for x in args[2:]] or [1, 2, 3, 4, 6]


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
    print("edge %d baseline count %d" % (EDGE, counts.get(EDGE, -1)))
    targets = WANT_FACES or [
        i + 1 for i, (_, _, _, loops, sides) in enumerate(faces)
        if sides is None and any(k == EDGE for loop in loops for k, _ in loop)
    ]
    print("faces using it: %s" % targets)

    for n in TRIALS:
        trial = {k: v for k, v in counts.items()}
        trial[EDGE] = n
        samples = {k: C._edge_samples(edges.FindKey(k), m, None) for k, m in trial.items()}
        total, allper, allarea = 0, [], []
        per_face = []
        for fi in targets:
            surf, bounds, rev, loops, sides = faces[fi - 1]
            try:
                p, t, nm = C._trim_mesh(surf, bounds, rev, loops, samples)
            except Exception as exc:
                print("  n=%d face %d: %s: %s" % (n, fi, type(exc).__name__, exc))
                continue
            p = np.asarray(p, dtype=float)
            A = p[t]
            inside = np.concatenate(
                [A.mean(1, keepdims=True), (A + np.roll(A, -1, axis=1)) * 0.5], axis=1
            )
            per = gap(surf.Surface().Surface(), inside.reshape(-1, 3)).reshape(len(t), -1).max(1)
            area = 0.5 * np.linalg.norm(
                np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]), axis=1
            )
            total += len(t)
            allper.append(per)
            allarea.append(area)
            per_face.append((fi, len(t), np.percentile(per, [50, 90, 99, 100])))
        per = np.concatenate(allper)
        print("  n=%d  %4d tris  p50 %6.2f p90 %6.2f p99 %6.2f max %6.2f"
              % (n, total, *np.percentile(per, [50, 90, 99, 100])))
        for fi, k, q in per_face:
            print("       face %d: %4d tris  p50 %6.2f p90 %6.2f p99 %6.2f max %6.2f"
                  % (fi, k, *q))


if __name__ == "__main__":
    main()
