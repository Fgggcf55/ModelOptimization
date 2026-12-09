"""Round 186: the analytic area of a face's UV rectangle, by quadrature.

The strip and the trim path disagree by 41% on face 9 (0.351 vs 0.594 m^2), and
their boundary UV both spans the full rectangle, so neither wiring is obviously
wrong.  This integrates |P_u x P_v| over the face's own UV bounds on a fine grid;
for a face whose trim is the whole rectangle that is the true area, and it says
which of the two meshes is inside.

    python tests/_scratch/_r186_quad_area.py [def] [face]
"""
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")

import numpy as np
from OCP.gp import gp_Pnt, gp_Vec
from OCP.XCAFDoc import XCAFDoc_ShapeTool

from forgebridge import cad_cells as C, cad_source

DEF = int(sys.argv[1]) if len(sys.argv) > 1 else 9
WANT = ([int(x) for x in sys.argv[2].split(",")] if len(sys.argv) > 2
        else [1, 2, 4, 5, 8, 9, 21, 24, 25, 26, 28, 29])
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
N = 60

_, label = cad_source.read_definition(STORE / ("%d.xbf" % DEF))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)

for index, (surf, bounds, _r, _l, sides) in enumerate(faces):
    if index + 1 not in WANT:
        continue
    (u0, u1), (v0, v1) = np.reshape(np.asarray(bounds, float), (2, 2))
    us = np.linspace(u0, u1, N)
    vs = np.linspace(v0, v1, N)
    total = 0.0
    p, du, dv = gp_Pnt(), gp_Vec(), gp_Vec()
    for u in us:
        for v in vs:
            surf.D1(float(u), float(v), p, du, dv)
            total += float(du.Crossed(dv).Magnitude())
    total *= (u1 - u0) * (v1 - v0) / (N - 1) ** 2 / 1e6
    print("face %2d  uv [%.4f,%.4f]x[%.4f,%.4f]  quad area %8.4f m2"
          % (index + 1, u0, u1, v0, v1, total))
