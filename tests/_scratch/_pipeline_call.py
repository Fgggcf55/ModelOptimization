"""Call the product entry point, so pipeline-level flags are actually exercised.

`def_tris` and `face_diff` call `_grid_mesh` and `_trim_mesh` directly, which is why no
`FB_STRIP_*` or `FB_BAND_*` flag ever changed their numbers (round 91).  The product goes
through `simplification.py` -> `tessellate(encoded, source, triangles, ratio, settings)`, and
that is where such a flag lives.  This encodes the definition's shape the way `capture` does,
calls `tessellate` at 12 degrees with ratio 1.0, and reports the triangle count.
"""
import base64
import io
import sys
import zlib
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")

import numpy as np
from OCP.BinTools import BinTools, BinTools_FormatVersion_CURRENT
from OCP.XCAFDoc import XCAFDoc_ShapeTool

from forgebridge import cad_cells as C, cad_source

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0

store = Path("tests/runs/hull4/out") / "USSnathonjames01assem.glb.cad"
_doc, label = cad_source.read_definition(store / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)

stream = io.BytesIO()
BinTools.Write_s(shape, stream, False, False, BinTools_FormatVersion_CURRENT)
encoded = base64.b64encode(zlib.compress(stream.getvalue())).decode("ascii")

# A source triangle set large enough not to trip the retention budget; ratio 1.0 makes
# `tessellate` return the first measured pass without the angle search.
triangles = np.zeros((60000, 3), dtype=np.int64)
from OCP.BRep import BRep_Tool
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.TopAbs import TopAbs_FACE
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS

BRepMesh_IncrementalMesh(shape, 0.2, False, 0.5, True)
points, tris = [], []
for raw in C._children(shape, TopAbs_FACE, TopoDS.Face_s):
    loc = TopLoc_Location()
    mesh = BRep_Tool.Triangulation_s(raw, loc)
    if mesh is None:
        continue
    base = len(points)
    trsf = loc.Transformation()
    for i in range(1, mesh.NbNodes() + 1):
        points.append(list(mesh.Node(i).Transformed(trsf).Coord()))
    for i in range(1, mesh.NbTriangles() + 1):
        a, b, c = mesh.Triangle(i).Get()
        tris.append([base + a - 1, base + b - 1, base + c - 1])
source = np.asarray(points, float)
triangles = np.asarray(tris, np.int64)
print("source mesh: %d vertices, %d triangles" % (len(source), len(triangles)))
result = C.tessellate(encoded, source, triangles, 1.0, (ANGLE, 0.0, 35.0))
pos, tri = result[0], result[1]
print("tessellate def %d at %.1f deg: %d vertices, %d triangles" % (IDENT, ANGLE, len(pos), len(tri)))
if len(result) > 3 and result[3]:
    params = result[3].get("cad_parameters", {})
    if params:
        print("cad_parameters: %s" % {k: params[k] for k in list(params)[:6]})

# How far the returned vertices sit from the source mesh.  The CAD shape and the glTF
# source live in different frames (the scene transform), so the shape's own tessellation
# cannot be compared directly -- the source mesh is already in the frame the output uses
# (round 128).
pts = np.asarray(pos, float)
worst = np.empty(len(pts))
for i, point in enumerate(pts):
    worst[i] = np.linalg.norm(np.asarray(source, float) - point, axis=1).min()
print("vertex distance to the source mesh: p50 %.3f  p90 %.3f  p99 %.3f  max %.3f mm"
      % (np.percentile(worst, 50), np.percentile(worst, 90),
         np.percentile(worst, 99), worst.max()))




