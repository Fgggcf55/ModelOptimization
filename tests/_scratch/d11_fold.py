"""Which cells of an odd grid run lost one triangle, and why.

Face 0 of def 11 paves a 3 x 15 grid and emits 75 triangles where 90 cells ask
for 90: 15 cells kept one triangle each.  This prints where they sit in the cell
order (row = v, column = u) and how far apart the two grid lines that bound them
are in space.

    ./runtime/python.exe tests/_scratch/d11_fold.py 11 0
"""
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))

from forgebridge import cad_cells as C  # noqa: E402

STORE = HERE.parent / "runs/hull4/out/USSnathonjames01assem.glb.cad"


def main():
    ident = int(sys.argv[1]) if len(sys.argv) > 1 else 11
    which = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    from OCP.XCAFDoc import XCAFDoc_ShapeTool
    from forgebridge import cad_source

    doc, label = cad_source.read_definition(STORE / ("%d.xbf" % ident))
    shape = XCAFDoc_ShapeTool.GetShape_s(label)
    faces, edges = C._faces(shape, tolerant=True)
    counts, _ = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})
    samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}

    surf, bounds, rev, loops, sides = faces[which]
    if not sides:
        print("face %d is not a grid face" % which)
        return
    nu, nv = sides[2]["cells"], sides[0]["cells"]
    p, t, n = C._grid_mesh(surf, bounds, rev, sides, samples)
    print("face %d  grid %d u x %d v  tris %d  pts %d" % (which, nu, nv, len(t), len(p)))

    # Walk the run the way ``_cad_layout`` now does and note the lone triangles.
    lone = []
    cell = 0
    index = 0
    while cell < len(t):
        if (cell + 1 < len(t) and t[cell, 0] == t[cell + 1, 0]
                and t[cell, 2] == t[cell + 1, 1]):
            cell += 2
        else:
            lone.append((index, cell))
            cell += 1
        index += 1
    print("cells emitted %d of %d; lone triangles %d" % (index, nu * nv, len(lone)))
    print("lone cell indices", [c for _, c in lone][:40])
    print("as (u col, v row)", [(c % nu, c // nu) for _, c in lone][:40])

    # Where the two triangles of one collapsed cell sit: the zero-area half has
    # two equal corners, so the surviving triangle's short side is the fold.
    for _, c in lone[:3]:
        tri = t[c]
        pts = np.asarray(p)[tri]
        side = np.linalg.norm(pts - np.roll(pts, -1, axis=0), axis=1)
        area = 0.5 * np.linalg.norm(np.cross(pts[1] - pts[0], pts[2] - pts[0]))
        print("  cell %d sides %s mm  area %.3e mm2"
              % (c, np.round(side, 6).tolist(), area))


if __name__ == "__main__":
    main()
