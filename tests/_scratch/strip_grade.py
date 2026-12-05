"""Can a graded column set reach MoI's count on a strip?

    python tests/_scratch/strip_grade.py [def] [face ...]

Face 22/30 records 21 columns at 12 degrees (equal arc, 46 mm each) and MoI paves
17 on the same face.  Section 159 showed on the plates that where the columns sit
matters more than how many there are: equal arc 22.573 mm, graded 14.469 on the
same 15 columns.  The plates were graded because their cells were wide; face 22
is a 46 mm strip and was never offered the same placement.

This asks the angle rule directly: for n = 13..21, grade the columns with
``_sag_grade`` and read the per-cell tangent turn on both boundary rows.  The
smallest n whose graded set stays under 12 degrees is the count the rule wants
once the placement is allowed to follow the curvature.
"""
import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.gp import gp_Pnt, gp_Vec

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
WANT = [int(x) for x in sys.argv[2:]] or [22, 30]
ANGLE = 12.0
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)


def cell_turn(curve, ts):
    p, v = gp_Pnt(), gp_Vec()
    tang = []
    for t in ts:
        curve.D1(float(t), p, v)
        tang.append(np.array(v.Coord(), float))
    tang = np.array(tang)
    out = []
    for i in range(len(ts) - 1):
        e0, e1 = tang[i], tang[i + 1]
        n0, n1 = np.linalg.norm(e0), np.linalg.norm(e1)
        if n0 < 1e-12 or n1 < 1e-12:
            out.append(0.0)
            continue
        out.append(float(np.degrees(np.arccos(np.clip(e0 @ e1 / (n0 * n1), -1, 1)))))
    return np.array(out)


for fi, (surf, bounds, rev, loops, sides) in enumerate(faces):
    if (fi + 1) not in WANT or not sides:
        continue
    face = fi + 1
    rows = [C._iso(surf, bounds, 0, f)[0] for f in (0.0, 1.0)]
    _, a, b = C._iso(surf, bounds, 0, 0.0)
    print("face %d  %dx%d  a=%.5f b=%.5f" % (face, sides[2]["cells"], sides[0]["cells"], a, b))
    for n in range(13, 22):
        arc = np.array(C._parameters(rows[0], n, a, b), float)
        grader = C._sag_grade(rows, n, a, b, 2.0)
        ta = max(float(cell_turn(r, arc).max()) for r in rows)
        tg = max(float(cell_turn(r, grader).max()) for r in rows)
        print("  n %2d  arc max %6.2f%s  graded max %6.2f%s"
              % (n, ta, " *" if ta > ANGLE else "  ",
                 tg, " *" if tg > ANGLE else "  "))
