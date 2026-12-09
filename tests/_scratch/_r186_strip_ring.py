"""Round 186: one strip row's ring, in order, in UV.

`_strip_mesh` fans every row from ring[0]; face 9's rows carry 5-6 vertices but only
cover ~60% of the surface their parameter strip carries.  Printing the ring order
shows whether the polygon is a proper quad with side points (ring[0], ring[1], ...,
ring[-1] walking the boundary) or a bow-tie.

    python tests/_scratch/_r186_strip_ring.py [def] [face] [rows...]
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
WANT = ([int(x) for x in sys.argv[3].split(",")] if len(sys.argv) > 3 else [0, 4, 8, 12])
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
start = 0
for k, count in enumerate(row_counts):
    block = t[start:start + count]
    start += count
    if k not in WANT:
        continue
    # Walk the fan: ring[0]=tri[0,0], ring[1]=tri[0,1], ring[2]=tri[0,2], then
    # each triangle (ring[0], ring[i], ring[i+1]) appends one vertex.
    ring = [int(block[0, 0]), int(block[0, 1]), int(block[0, 2])]
    for tri in block[1:]:
        ring.append(int(tri[2]))
    print("row %2d  %.5f m2  ring %d" % (k, area[start - count:start].sum() / 1e6, len(ring)))
    for v in ring:
        print("    uv (%8.4f, %8.4f)" % (uv[v, 0], uv[v, 1]))
