"""Per-face forensic table: what kind of face, and how far the 125 reading is.

    python tests/_scratch/base_types.py <def>

For every grid face: surface type, u/v side counts, the mid-line reading that
``_pave_base`` would use, and whether the face touches a trim loop.  Used to find
a criterion that separates the faces 125 helps (Hull4 11/12/13/22) from the ones
it hurts (def 6's 3/30).
"""
import sys

sys.path.insert(0, "tests")
sys.path.insert(0, "app")

from pathlib import Path

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

DEF = int(sys.argv[1])
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")

doc, label = cad_source.read_definition(STORE / ("%d.xbf" % DEF))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
extras = {}
counts, est = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, extras)

names = {0: "plane", 1: "cyl", 2: "cone", 3: "sphere", 4: "torus",
         5: "bezier", 6: "bspline", 7: "rev", 8: "extr", 9: "offs",
         10: "other"}

print("def %d  faces %d" % (DEF, len(faces)))
for fi, (surf, bounds, rev, loops, sides) in enumerate(faces):
    if not sides:
        continue
    kind = int(surf.GetType())
    read = []
    for axis in (0, 1):
        curve, a, b = C._iso(surf, bounds, axis, 0.5)
        from OCP.GCPnts import GCPnts_AbscissaPoint
        read.append(int(GCPnts_AbscissaPoint.Length_s(curve, a, b) / 125.0) + 1)
    # A trim loop is a loop whose keys are not all grid sides of this face.
    side_keys = {k for e in sides.values() for k, _ in e["segs"]}
    trimmed = any(k not in side_keys for loop in (loops or ()) for k, _ in loop)
    print("face %2d %-7s u=%-3d v=%-3d  read %d/%d  loops=%d trim=%s"
          % (fi + 1, names.get(kind, str(kind)), sides[2]["cells"],
             sides[0]["cells"], read[0], read[1], len(loops or ()), trimmed))
