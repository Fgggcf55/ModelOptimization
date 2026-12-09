"""Round 188: per-face area of the *source* mesh, the reference the gates quote.

The band/trim/quadrature numbers disagree by 2% on face 26 (10.233 band, 10.033 trim
mesh, 10.273 parameter-rectangle integral).  The part's own BRepMesh is 0.2 mm fine,
so its per-face triangles are the best available "true area" reference: they are what
gate 2's 61.35 is made of.  This prints each face's source-mesh area.

    python tests/_scratch/_r188_source_area.py [def]
"""
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")

import numpy as np
from OCP.BRep import BRep_Tool
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.TopAbs import TopAbs_FACE
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS
from OCP.XCAFDoc import XCAFDoc_ShapeTool

from forgebridge import cad_cells as C, cad_source

DEF = int(sys.argv[1]) if len(sys.argv) > 1 else 9
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")

_, label = cad_source.read_definition(STORE / ("%d.xbf" % DEF))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
BRepMesh_IncrementalMesh(shape, 0.2, False, 0.5, True)

total = 0.0
for index, raw in enumerate(C._children(shape, TopAbs_FACE, TopoDS.Face_s)):
    loc = TopLoc_Location()
    mesh = BRep_Tool.Triangulation_s(raw, loc)
    if mesh is None:
        print("face %2d  no mesh" % (index + 1))
        continue
    trsf = loc.Transformation()
    pts = [mesh.Node(i).Transformed(trsf).Coord() for i in range(1, mesh.NbNodes() + 1)]
    P = np.asarray(pts, float)
    A = np.asarray([mesh.Triangle(i).Get() for i in range(1, mesh.NbTriangles() + 1)],
                   np.int64) - 1
    tri = P[A]
    area = 0.5 * np.linalg.norm(
        np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1).sum() / 1e6
    total += area
    print("face %2d  %5d tris  %8.4f m2" % (index + 1, len(A), area))
print("total %.4f m2" % total)
