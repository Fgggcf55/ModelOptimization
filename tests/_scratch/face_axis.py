"""One face's own column reading, before any settle with its neighbours.

    python tests/_scratch/face_axis.py [face] [axis] [def]

``_grid_counts`` settles a shared edge up to the largest count any face on it
asks for, so a face's recorded columns are the *result* of a vote, not its own
reading.  Face 22 records 21 columns and MoI paves 17; this probe asks the face
alone, which is where the 13 comes from.
"""
import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

WANT = int(sys.argv[1]) if len(sys.argv) > 1 else 22
AXIS = int(sys.argv[2]) if len(sys.argv) > 2 else 0
IDENT = int(sys.argv[3]) if len(sys.argv) > 3 else 9
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
surf, bounds, rev, loops, sides = faces[WANT - 1]
print("face %d axis %d  bounds %s" % (WANT, AXIS, np.round(bounds, 6)))
for angle in (5, 8, 10, 12, 14, 16, 20, 30):
    n = C._axis_count(surf, bounds, AXIS, (float(angle), 0.0, 35.0), 480000)
    print("  angle %2d -> n %d" % (angle, n))
