"""The deviation gates, measured on the mesh the pipeline actually returns.

`deviation.py` grades the mesher's own output per face, so it never sees the strip path
or any `FB_*` switch (round 125).  This grades `cad_cells.tessellate` instead -- the entry
`simplification.py` calls -- and measures each returned triangle against the *analytic*
surfaces, the reading the release table quotes.

Round 126 first used the nearest node of the shape's BRepMesh.  That reference had 68
nodes at the default angular deflection, so "nearest node" could be millimetres away on a
flat facet even when the vertex sat exactly on the surface, and the output is written in
metres while the reference is in millimetres (line 7882 multiplies by 0.001).  The old
0.060 / 0.091 mm was that artefact -- the fixture touches the origin, so every vertex
looked close to the origin node.  Projection onto the surface has neither problem.

    python tests/_scratch/_pipeline_gate.py <step> [glb] [angle]

Without a glb the source mesh is the shape's own per-face tessellation, which never welds
across vertices, so set FB_SKIP_CONNECTIVITY=1 to get past the baseline check; the
tessellation itself does not read the source positions geometrically.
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
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_Reader
from OCP.TopAbs import TopAbs_FACE
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS
from OCP.gp import gp_Pnt

from forgebridge import cad_cells as C
from forgebridge.glb import Scene

STEP = Path(sys.argv[1] if len(sys.argv) > 1 else "tests/fixtures/quarter_cyl.step")
GLB = Path(sys.argv[2]) if len(sys.argv) > 2 else None
ANGLE = float(sys.argv[3] if len(sys.argv) > 3 else 12.0)

reader = STEPControl_Reader()
if reader.ReadFile(str(STEP)) != IFSelect_RetDone:
    raise SystemExit("cannot read %s" % STEP)
reader.TransferRoots()
shape = reader.OneShape()
faces, edges = C._faces(shape, tolerant=True)

if GLB is not None and GLB.is_file():
    scene = Scene(GLB)
    primitive = scene.data["meshes"][0]["primitives"][0]
    source = np.asarray(scene.accessor(primitive["attributes"]["POSITION"]), float).copy()
    triangles = (np.asarray(scene.accessor(primitive["indices"]), np.int64).ravel() // 3).reshape(-1, 3)
    scene.close()
else:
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

stream = io.BytesIO()
BinTools.Write_s(shape, stream, False, False, BinTools_FormatVersion_CURRENT)
encoded = base64.b64encode(zlib.compress(stream.getvalue())).decode("ascii")
result = C.tessellate(encoded, source, triangles, 1.0, (ANGLE, 0.0, 35.0))
pos = np.asarray(result[0], float) * 1000.0
tri = np.asarray(result[1])
print("mesh: %d vertices, %d triangles" % (len(pos), len(tri)))
parameters = result[3].get("cad_parameters", {})
print("cad_parameters: angle %s  connectivity_skipped %s"
      % (parameters.get("angle_deg"), parameters.get("connectivity_skipped")))


def gap(surf, pts):
    out = np.empty(len(pts))
    for i, p in enumerate(pts):
        if isinstance(surf, BRepAdaptor_Surface):
            projection = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), surf.Surface().Surface())
            out[i] = projection.LowerDistance() if projection.NbPoints() else 1e9
        else:
            out[i] = abs(surf.Distance(gp_Pnt(*p)))
    return out


def wpct(value, weight, q):
    order = np.argsort(value)
    v, c = np.asarray(value)[order], np.cumsum(np.asarray(weight)[order])
    return float(np.interp(q / 100.0 * c[-1], c, v))


def grade(name, points, triangles):
    A = points[triangles]
    area = 0.5 * np.linalg.norm(np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]), axis=1)
    probes = np.concatenate([A.mean(1, keepdims=True),
                             (A + np.roll(A, -1, axis=1)) * 0.5], axis=1).reshape(-1, 3)
    near = np.full(len(probes), np.inf)
    for surf, _b, _r, _l, _s in faces:
        near = np.minimum(near, gap(surf, probes))
    per = near.reshape(len(triangles), 4).max(1)
    print("%-8s tris %5d  p50 %.3f  p90 %.3f  p99 %.3f  max %.3f mm"
          % (name, len(per), *np.percentile(per, [50, 90, 99, 100])))
    print("         by area: p50 %.3f  p90 %.3f  p99 %.3f mm"
          % tuple(wpct(per, area, q) for q in (50, 90, 99)))


grade("source", source * 1000.0, triangles)
grade("result", pos, tri)
