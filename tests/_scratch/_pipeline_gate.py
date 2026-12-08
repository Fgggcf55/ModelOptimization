"""The deviation gates, measured on what the pipeline actually returns.

`deviation.py` (like `def_tris` and `face_diff`) calls `_grid_mesh` / `_trim_mesh` directly, so
it never sees the strip path or any `FB_*` pipeline switch (round 125).  This runs
`tessellate`, takes the mesh that comes back, and measures how far its vertices sit from the
CAD surfaces: the reference is the shape's own BRepMesh, sampled at 0.2 mm, which lands on the
surfaces by construction.  The numbers are a gate proxy, not the area-weighted reading the
release table uses, but they answer the only question that matters here -- did the strip make
the mesh worse.
"""
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")

import numpy as np
from OCP.BRep import BRep_Tool
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_Reader
from OCP.TopAbs import TopAbs_FACE
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS

from forgebridge import cad_cells as C
from forgebridge.glb import Scene

STEP = Path(sys.argv[1] if len(sys.argv) > 1 else "tests/fixtures/quarter_cyl.step")
GLB = Path(sys.argv[2] if len(sys.argv) > 2 else "tests/_scratch/_quarter/quarter_cyl.glb")
ANGLE = float(sys.argv[3]) if len(sys.argv) > 3 else 12.0

reader = STEPControl_Reader()
if reader.ReadFile(str(STEP)) != IFSelect_RetDone:
    raise SystemExit("cannot read %s" % STEP)
reader.TransferRoots()
shape = reader.OneShape()

# Reference points: the shape's own tessellation, on the surfaces.
BRepMesh_IncrementalMesh(shape, 0.2, False, 0.5, True)
reference = []
for raw in C._children(shape, TopAbs_FACE, TopoDS.Face_s):
    loc = TopLoc_Location()
    mesh = BRep_Tool.Triangulation_s(raw, loc)
    if mesh is None:
        continue
    trsf = loc.Transformation()
    reference.extend(mesh.Node(i).Transformed(trsf).Coord()
                     for i in range(1, mesh.NbNodes() + 1))
reference = np.asarray(reference, float)

scene = Scene(GLB)
prim = scene.data["meshes"][0]["primitives"][0]
source = np.asarray(scene.accessor(prim["attributes"]["POSITION"]), float).copy()
real = (np.asarray(scene.accessor(prim["indices"]), np.int64).ravel() // 3).reshape(-1, 3)
uniq, inverse = np.unique(np.round(source, 3), axis=0, return_inverse=True)
source = uniq
real = np.asarray(inverse).reshape(-1)[real]

import base64
import io
import zlib

from OCP.BinTools import BinTools, BinTools_FormatVersion_CURRENT

stream = io.BytesIO()
BinTools.Write_s(shape, stream, False, False, BinTools_FormatVersion_CURRENT)
encoded = base64.b64encode(zlib.compress(stream.getvalue())).decode("ascii")
pos, tri = C.tessellate(encoded, source, real, 1.0, (ANGLE, 0.0, 35.0))[:2]
pos = np.asarray(pos, float)
print("mesh: %d vertices, %d triangles" % (len(pos), len(tri)))

worst = np.empty(len(pos))
for i, point in enumerate(pos):
    worst[i] = np.linalg.norm(reference - point, axis=1).min()
print("vertex distance to the CAD surfaces: p50 %.3f  p90 %.3f  p99 %.3f  max %.3f mm"
      % (np.percentile(worst, 50), np.percentile(worst, 90),
         np.percentile(worst, 99), worst.max()))
