"""Round 191: the sag of a trim band, along its cells and across its single span.

At 30 degrees the product's worst face is 29 (56.6 mm) and 21 (27.8 mm): `_TRIM_BAND`
paves them as one row of cells, and unlike `_STRAIGHT_BAND` there is no sag guard on
that path.  Before adding one, this measures both directions at 12 and 30 degrees so
the guard can be set where it refuses 30 degrees' band and keeps 12 degrees' band.

    python tests/_scratch/_r191_band_sag.py [def]
"""
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")

import numpy as np
from OCP.XCAFDoc import XCAFDoc_ShapeTool

from forgebridge import cad_cells as C, cad_source

DEF = int(sys.argv[1]) if len(sys.argv) > 1 else 9
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
WANT = [4, 5, 21, 26, 29]
BUDGET = 119592

_, label = cad_source.read_definition(STORE / ("%d.xbf" % DEF))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)


def span_sag(surf, bounds, axis):
    """Chord sag across the one-cell direction (the band's `other` axis)."""
    other = 1 - axis
    curve, a, b = C._iso(surf, bounds, other, 0.5)
    return float(C._chord_sag(curve, float(a), float(b)))


for angle in (12.0, 30.0):
    print("== %.0f deg (budget %.1f mm) ==" % (angle, C._BAND_SAG_MM))
    for fi in WANT:
        surf, bounds, _r, _l, sides = faces[fi - 1]
        if sides:
            continue
        across = [C._axis_count(surf, bounds, a, (angle, 0.0, 35.0), BUDGET) for a in (0, 1)]
        if min(across) != 1 or max(across) <= 1:
            print("face %2d not a band: %s" % (fi, across))
            continue
        axis = 0 if across[1] == 1 else 1
        cells = int(max(across))
        along = C._band_cell_sag(surf, bounds, axis, cells)
        across_sag = span_sag(surf, bounds, axis)
        print("face %2d band axis %d cells %2d  along-cell sag %7.3f  span sag %7.3f"
              % (fi, axis, cells, along, across_sag))
