"""Round 187: the trimmed domain's own area, as a reference for the band's +1.8%.

`_band_mesh` spans the parameter rectangle; on a pole-sided face that can pave outside
the trim.  `_trim_mesh` triangulates the face's actual boundary rings (lifted to the
surface), so its area is the best local reference for "how much face is there".  This
calls it directly on a few grid faces and prints triangles and area.

    python tests/_scratch/_r187_trim_ref.py [def] [faces]
"""
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")

import numpy as np
from OCP.XCAFDoc import XCAFDoc_ShapeTool

from forgebridge import cad_cells as C, cad_source

DEF = int(sys.argv[1]) if len(sys.argv) > 1 else 9
WANT = ([int(x) for x in sys.argv[2].split(",")] if len(sys.argv) > 2
        else [11, 16, 22, 26, 28, 30])
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")

_, label = cad_source.read_definition(STORE / ("%d.xbf" % DEF))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True, classes={})
extras = {}
counts, _est = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 119592, extras)
samples = {k: C._edge_samples(edges.FindKey(k), n, extras.get(k)) for k, n in counts.items()}

for fi in WANT:
    surf, bounds, rev, loops, sides = faces[fi - 1]
    try:
        p, t, _n = C._trim_mesh(surf, bounds, rev, loops, samples, 12.0)
    except Exception as exc:  # noqa: BLE001
        print("face %2d trim mesh failed: %s" % (fi, exc))
        continue
    area = C._mesh_area(np.asarray(p, float), np.asarray(t, np.int64)) / 1e6
    print("face %2d trim mesh: %4d tris  %8.4f m2" % (fi, len(t), area))
    if sides:
        # Where each side's boundary samples really sit, in the surface's UV.  A side
        # that stops short of the parameter bound is the trim the band ignores.
        for k in sorted(sides):
            entry = sides[k]
            if entry["pole"] or not entry["segs"]:
                print("   side %d pole/short" % k)
                continue
            pts = C._side_points(entry, samples)
            uv = np.asarray(C._surface_uv(surf, bounds, [pts])[0], float)
            print("   side %d uv u[%.4f,%.4f] v[%.4f,%.4f]  (%d pts)"
                  % (k, uv[:, 0].min(), uv[:, 0].max(), uv[:, 1].min(), uv[:, 1].max(),
                     len(uv)))
