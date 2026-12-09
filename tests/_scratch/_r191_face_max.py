"""Round 191: the product mesh's worst face at a given angle.

`_app_chain_def9` reports only the part's percentiles, so the 30 degree product's
56.014 mm max has no owner.  The tessellation records each face's triangle count
(`face_triangles`), so this grades every triangle against *its own* face's surface and
prints the per-face max, the same ruler `deviation.py` uses.

    FB_PAVE_FLOOR=1 python tests/_scratch/_r191_face_max.py [def] [angle]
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
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BinTools import BinTools, BinTools_FormatVersion_CURRENT
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.TopAbs import TopAbs_FACE
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.gp import gp_Pnt

from forgebridge import cad_cells as C, cad_source

DEF = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 30.0
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")

_, label = cad_source.read_definition(STORE / ("%d.xbf" % DEF))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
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
print("angle %.1f: %d triangles, sag budget %.1f" % (ANGLE, len(tri), C._BAND_SAG_MM))

rows, start = [], 0
for index, count in enumerate(counts):
    if not count:
        continue
    block = tri[start:start + count]
    start += count
    A = pos[block]
    probes = np.concatenate([A.mean(1, keepdims=True),
                             (A + np.roll(A, -1, axis=1)) * 0.5], axis=1).reshape(-1, 3)
    surf = faces[index][0]
    gaps = np.empty(len(probes))
    for i, p in enumerate(probes):
        if isinstance(surf, BRepAdaptor_Surface):
            pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), surf.Surface().Surface())
            gaps[i] = pr.LowerDistance() if pr.NbPoints() else 1e9
        else:
            gaps[i] = abs(surf.Distance(gp_Pnt(*p)))
    per = gaps.reshape(count, 4).max(1)
    rows.append((float(per.max()), index + 1, count,
                 float(np.percentile(per, 90)), float(per.mean())))

rows.sort(reverse=True)
print("%8s %4s %6s %8s %8s" % ("max mm", "face", "tris", "p90 mm", "mean mm"))
for top, face, count, p90, mean in rows[:12]:
    print("%8.3f %4d %6d %8.3f %8.3f" % (top, face, count, p90, mean))
