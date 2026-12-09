"""Round 186: per-row chord sag across face 9's strip rows.

`_strip_fits` measures the chord sag of the crossed direction once, on the mid-line
(u = 0.5).  Face 9's rows lose area progressively toward u = 1, so either the sag
grows along u or the loss is not sag at all.  This prints, for every row, the row's
own chord length, the surface's v-arc length at the same u, the sag between them,
and the row's 3D area, so the mechanism can be read.

    python tests/_scratch/_r186_strip_sag.py [def] [face]
"""
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")

import numpy as np
from OCP.GCPnts import GCPnts_AbscissaPoint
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
axis = C._strip_end(known)
other = 1 - axis
print("face %d axis %d other %d rows %d bounds %s"
      % (FACE, axis, other, rows, np.round(np.asarray(bounds, float), 4).tolist()))

# The face's own boundary, in UV.  If this reaches past ``bounds`` the strip's
# one-cell span is measured on a window smaller than the face.
chains = []
for loop in loops:
    pieces = [samples[k][::-1] if rev else samples[k] for k, rev in loop]
    chains.append(np.vstack([p if not i else p[1:] for i, p in enumerate(pieces)]))
rings = [np.asarray(ring, float) for ring in C._surface_uv(surf, bounds, chains)]
flat = np.vstack(rings)
print("boundary uv: u[%.4f,%.4f] v[%.4f,%.4f]  (%d points)"
      % (flat[:, 0].min(), flat[:, 0].max(), flat[:, 1].min(), flat[:, 1].max(),
         len(flat)))

curve, a, b = C._iso(surf, bounds, axis, 0.5)
ts = np.asarray(C._parameters(curve, rows, a, b), float)
alo, ahi = float(bounds[2 * axis]), float(bounds[2 * axis + 1])

for k in range(rows):
    t0, t1 = float(ts[k]), float(ts[k + 1])
    # The curve along the span (the direction one cell has to carry), taken at the
    # row's mid parameter; `_iso(..., other, frac)` returns exactly that iso.
    frac = ((t0 + t1) * 0.5 - alo) / (ahi - alo) if ahi > alo else 0.5
    across, va, vb = C._iso(surf, bounds, other, frac)
    chord = float(np.linalg.norm(
        np.asarray(across.Value(float(va)).Coord(), float)
        - np.asarray(across.Value(float(vb)).Coord(), float)))
    arc = float(GCPnts_AbscissaPoint.Length_s(across, float(va), float(vb)))
    sag = float(C._chord_sag(across, float(va), float(vb)))
    print("row %2d u[%.3f,%.3f] chord %7.3f  arc %7.3f  sag %7.3f  arc/chord %.2f"
          % (k, t0, t1, chord, arc, sag, arc / chord if chord > 1e-9 else float("inf")))
