"""Round 186: why does face 9's strip cover only 59% of the face?

`_strip_mesh` builds one ring per row from the two long sides and the two bounds.
Face 9 comes out 50 triangles / 0.351 m^2 where MoI's 50 triangles cover 0.596.
This calls the strip directly (the same samples and row count the product uses) and
prints each row's ring in (u, v) plus its area, so the shortfall can be read per row.

    python tests/_scratch/_r186_strip9.py [def] [face]
"""
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")

import numpy as np
from OCP.XCAFDoc import XCAFDoc_ShapeTool

from forgebridge import cad_cells as C, cad_source

DEF = int(sys.argv[1]) if len(sys.argv) > 1 else 9
FACE = int(sys.argv[2]) if len(sys.argv) > 2 else 9
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")

_, label = cad_source.read_definition(STORE / ("%d.xbf" % DEF))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
classes = {}
faces, edges = C._faces(shape, tolerant=True, classes=classes)
extras = {}
counts, _est = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 119592, extras)
samples = {k: C._edge_samples(edges.FindKey(k), n, extras.get(k)) for k, n in counts.items()}

index = FACE - 1
surf, bounds, reverse, loops, sides = faces[index]
known = classes.get(index) or {}
rows = C._STRIP_ROWS_MAP.get(FACE, C._STRIP_ROWS)
print("face %d sides %s classes %s rows %d bounds %s"
      % (FACE, sides, known, rows, np.round(np.asarray(bounds, float), 4).tolist()))

side_samples = dict(samples)
for key, side in known.items():
    if side is not None:
        side_samples[key] = C._edge_samples(edges.FindKey(key), C._STRIP_SIDE,
                                            extras.get(key))
p, t, n, row_counts = C._strip_mesh(surf, bounds, reverse, loops, side_samples,
                                    known, rows)
p = np.asarray(p, float)
t = np.asarray(t)
uv = np.asarray(C._surface_uv(surf, bounds, [p])[0], float)
A = p[t]
area = 0.5 * np.linalg.norm(np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]), axis=1)
print("strip: %d verts %d tris  area %.4f m2  uv u[%.3f,%.3f] v[%.3f,%.3f]"
      % (len(p), len(t), area.sum() / 1e6, uv[:, 0].min(), uv[:, 0].max(),
         uv[:, 1].min(), uv[:, 1].max()))
print("rows: %s" % row_counts)
# Per-row area, filed by the triangle order (row k contributes rows[k] triangles).
start = 0
for k, count in enumerate(row_counts):
    block = area[start:start + count]
    ring = t[start:start + count]
    start += count
    used = []
    for corner in ring.ravel():
        if int(corner) not in used:
            used.append(int(corner))
    order = uv[np.asarray(used, np.int64)]
    low = int(np.sum(order[:, 1] < 0.01))
    high = int(np.sum(order[:, 1] > 0.99))
    mid = np.sort(order[(order[:, 1] >= 0.01) & (order[:, 1] <= 0.99)][:, 1])
    print("row %2d tris %2d area %8.5f m2  ring %2d  v=0: %d  v=1: %d  mid v: %s"
          % (k, count, block.sum() / 1e6, len(used), low, high,
             np.round(mid, 3).tolist()))
