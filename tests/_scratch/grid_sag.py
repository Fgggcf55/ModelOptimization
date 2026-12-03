"""Read a grid face's rows against the relative chord-height law.

    python tests/_scratch/grid_sag.py [def] [angle]

Same ruler as ``FB_REL_SAG`` / ``FB_GRID_SAG``: a chord may stand ``L/1000`` off
the row it spans, where ``L`` is that row's own arc length.  This prints what the
settled mesh actually reads, per face and axis, so the ratio can be quoted
without turning either switch on (§122.2):

    face  axis  cells   L mm   allow   sag mm  ratio

``ratio`` > 1 means the row is *coarser* than the law allows, i.e. there is no
cell to give back; < 1 means it is finer and ``FB_GRID_SAG`` has something to
take.  ``sag`` is the worst of the three rows (both bounds and the midline),
read on the nodes the grid actually builds.
"""
import sys

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
from pathlib import Path

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")

doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, {})

print("face  axis  cells      L mm   allow    sag mm  ratio")
worst = []
for ti, (surf, bounds, _, _, sides) in enumerate(faces):
    if not sides:
        continue
    for axis in (0, 1):
        n = max(int(sides[(2, 3)[axis]]["cells"]), int(sides[(0, 1)[axis]]["cells"]))
        if n < 2:
            continue
        curve, a, b = C._iso(surf, bounds, axis, 0.5)
        length = C.GCPnts_AbscissaPoint.Length_s(curve, a, b)
        if not (length > 1e-9):
            continue
        allow = length / 1000.0
        sag = max(C._row_sag(surf, bounds, axis, f, n) for f in (0.0, 0.5, 1.0))
        ratio = sag / allow if allow > 0 else 0.0
        print(
            "%4d  %4d  %6d  %8.0f  %6.2f  %9.3f  %5.2f"
            % (ti + 1, axis, n, length, allow, sag, ratio)
        )
        if n >= 8:
            worst.append((ratio, ti + 1, axis, n, length, sag, allow))

print()
print("rows with >=8 cells, worst ratios:")
for ratio, face, axis, n, length, sag, allow in sorted(worst, reverse=True)[:8]:
    print(
        "  face %2d axis %d  %3d cells  L %7.0f  sag %6.2f  allow %5.2f  ratio %.2f"
        % (face, axis, n, length, sag, allow, ratio)
    )
