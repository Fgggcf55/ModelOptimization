"""One line per STEP: triangle count and worst deviation, with the strip as configured.

Run once with `FB_STRIP_TRIM=0` and once with `1` to compare models other than hull4's
calibrated faces.  The point of the comparison is the guard added in `_strip_fits`: a
face whose one-cell span sags past the angle's budget keeps the trim triangulation, so
`strip on` and `strip off` must agree wherever that guard fires.

    FB_SKIP_CONNECTIVITY=1 python tests/_scratch/_strip_sweep.py <step>...
"""
import base64
import io
import sys
import zlib
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BinTools import BinTools, BinTools_FormatVersion_CURRENT
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_Reader
from OCP.TopAbs import TopAbs_FACE
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS
from OCP.gp import gp_Pnt

from forgebridge import cad_cells as C

ANGLE = 12.0


def gap(surf, pts):
    out = np.empty(len(pts))
    for i, p in enumerate(pts):
        if isinstance(surf, BRepAdaptor_Surface):
            pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), surf.Surface().Surface())
            out[i] = pr.LowerDistance() if pr.NbPoints() else 1e9
        else:
            out[i] = abs(surf.Distance(gp_Pnt(*p)))
    return out


for text in sys.argv[1:]:
    path = Path(text)
    reader = STEPControl_Reader()
    if reader.ReadFile(str(path)) != IFSelect_RetDone:
        print("%-28s unreadable" % path.name)
        continue
    reader.TransferRoots()
    shape = reader.OneShape()
    faces, edges = C._faces(shape, tolerant=True)
    BRepMesh_IncrementalMesh(shape, 0.2, False, 0.5, True)
    points, tris = [], []
    for raw in C._children(shape, TopAbs_FACE, TopoDS.Face_s):
        loc = TopLoc_Location()
        mesh = BRep_Tool = __import__("OCP.BRep", fromlist=["BRep_Tool"]).BRep_Tool.Triangulation_s(raw, loc)
        if mesh is None:
            continue
        base = len(points)
        trsf = loc.Transformation()
        points.extend(mesh.Node(i).Transformed(trsf).Coord() for i in range(1, mesh.NbNodes() + 1))
        for i in range(1, mesh.NbTriangles() + 1):
            a, b, c = mesh.Triangle(i).Get()
            tris.append([base + a - 1, base + b - 1, base + c - 1])
    source = np.asarray(points, float)
    triangles = np.asarray(tris, np.int64)
    stream = io.BytesIO()
    BinTools.Write_s(shape, stream, False, False, BinTools_FormatVersion_CURRENT)
    encoded = base64.b64encode(zlib.compress(stream.getvalue())).decode("ascii")
    try:
        result = C.tessellate(encoded, source, triangles, 1.0, (ANGLE, 0.0, 35.0))
    except Exception as exc:
        print("%-28s raised %s: %s" % (path.name, type(exc).__name__, exc))
        continue
    pos = np.asarray(result[0], float) * 1000.0
    tri = np.asarray(result[1])
    runs = result[3].get("cad_runs", [])
    strips = sum(1 for run in runs if run[0] == "strip")
    A = pos[tri]
    area = 0.5 * np.linalg.norm(np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]), axis=1)
    probes = np.concatenate([A.mean(1, keepdims=True), (A + np.roll(A, -1, axis=1)) * 0.5],
                            axis=1).reshape(-1, 3)
    near = np.full(len(probes), np.inf)
    for surf, _b, _r, _l, _s in faces:
        near = np.minimum(near, gap(surf, probes))
    per = near.reshape(len(tri), 4).max(1)
    print("%-28s tris %5d  strip %2d  p50 %6.3f p99 %7.3f max %8.3f mm"
          % (path.name, len(tri), strips, np.percentile(per, 50),
             np.percentile(per, 99), per.max()))
