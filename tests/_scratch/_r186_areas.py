"""Round 186: where do the 0.4 square metres go when the 26/28 bands are refused?

The product chain loses 61.34 -> 60.93 m^2 when `FB_BAND_SAG_MM=10` sends faces
26/28 back to the grid, which is what puts gate 2 (area within 0.5% of the source)
out of reach.  This prints each face's triangle count *and* its own area, filed by
the `face_triangles` the tessellation records, so the difference can be read per
face instead of on the part total.

    FB_BAND_SAG_MM=... python tests/_scratch/_r186_areas.py [def] [angle]
"""
import base64
import io
import sys
import zlib
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")

import numpy as np
from OCP.BRep import BRep_Tool
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BinTools import BinTools, BinTools_FormatVersion_CURRENT
from OCP.TopAbs import TopAbs_FACE
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS
from OCP.XCAFDoc import XCAFDoc_ShapeTool

from forgebridge import cad_cells as C, cad_source

DEF = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")

_, label = cad_source.read_definition(STORE / ("%d.xbf" % DEF))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True, classes={})
BRepMesh_IncrementalMesh(shape, 0.2, False, 0.5, True)
points, tris = [], []
for raw in C._children(shape, TopAbs_FACE, TopoDS.Face_s):
    loc = TopLoc_Location()
    mesh = BRep_Tool.Triangulation_s(raw, loc)
    if mesh is None:
        continue
    base = len(points)
    trsf = loc.Transformation()
    points.extend(mesh.Node(i).Transformed(trsf).Coord()
                  for i in range(1, mesh.NbNodes() + 1))
    for i in range(1, mesh.NbTriangles() + 1):
        a, b, c = mesh.Triangle(i).Get()
        tris.append([base + a - 1, base + b - 1, base + c - 1])
source = np.asarray(points, float)
triangles = np.asarray(tris, np.int64)

stream = io.BytesIO()
BinTools.Write_s(shape, stream, False, False, BinTools_FormatVersion_CURRENT)
encoded = base64.b64encode(zlib.compress(stream.getvalue())).decode("ascii")

result = C.tessellate(encoded, source, triangles, 0.01, (ANGLE, 0.0, 35.0))
pos = np.asarray(result[0], float) * 1000.0
tri = np.asarray(result[1], np.int64)
counts = result[3].get("face_triangles") or []
print("sag budget %.1f mm, %d triangles" % (C._BAND_SAG_MM, len(tri)))
start, total = 0, 0.0
for index, count in enumerate(counts):
    block = tri[start:start + count] if count else np.zeros((0, 3), np.int64)
    start += count
    if not count:
        print("face %2d  %4d tris  %8.3f m2" % (index + 1, 0, 0.0))
        continue
    A = pos[block]
    area = 0.5 * np.linalg.norm(
        np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]), axis=1).sum() / 1e6
    total += area
    print("face %2d  %4d tris  %8.3f m2" % (index + 1, count, area))
print("total %.3f m2" % total)
