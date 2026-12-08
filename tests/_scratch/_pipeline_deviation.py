"""The seven gates, measured on the mesh the product pipeline returns.

`deviation.py` grades `_grid_mesh` / `_trim_mesh` per face, so it cannot see the strip
path (round 125).  This grades `cad_cells.tessellate` instead -- the same entry the
product calls -- and projects each returned triangle's centroid and edge midpoints onto
the *analytic* surfaces, exactly the way the release table is read: plain and
area-weighted percentiles plus the over-threshold area shares.

Frame: `tessellate` assembles in millimetres and multiplies by 0.001 on the way out
(line 7882), while `simplification.py` hands it GLB positions, which are metres.  The
mesh is therefore read back with x1000 here.  Round 126's 0.091 mm came from comparing
metres against a millimetre reference without that factor, on a model touching the
origin -- every vertex looked close to the origin node.

    python tests/_scratch/_pipeline_deviation.py [def] [angle]

The source mesh here is the shape's own per-face tessellation, which never welds across
vertices, so the baseline check needs `FB_SKIP_CONNECTIVITY=1`; the tessellation itself
does not read the source positions geometrically.  `_app_chain_def9.py` runs the same
definitions through the product's `baseline()` + `simplify_glb()` with the check on, and
returns the same numbers.
"""
import base64
import io
import sys
import zlib

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np
from pathlib import Path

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

IDENT = int(sys.argv[1] if len(sys.argv) > 1 else 9)
ANGLE = float(sys.argv[2] if len(sys.argv) > 2 else 12.0)
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")

doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)

# A real source mesh: the shape's own tessellation.  `simplification.py` feeds the GLB
# positions instead, but the connectivity check only reads counts and edges, so this is
# the same gate the product runs -- and it lets the check stay on.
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
pos, tri, record = np.asarray(result[0], float) * 1000.0, np.asarray(result[1]), result[3]
params = record.get("cad_parameters", {})
print("def %d @ %.1f deg: %d vertices, %d triangles  (source %d)"
      % (IDENT, ANGLE, len(pos), len(tri), len(triangles)))
print("cad_parameters: angle %s  connectivity_skipped %s  target_unreachable %s"
      % (params.get("angle_deg"), params.get("connectivity_skipped"),
         params.get("target_unreachable")))


def gap(surf, pts):
    out = np.empty(len(pts))
    for i, p in enumerate(pts):
        if isinstance(surf, BRepAdaptor_Surface):
            pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), surf.Surface().Surface())
            out[i] = pr.LowerDistance() if pr.NbPoints() else 1e9
        else:
            out[i] = abs(surf.Distance(gp_Pnt(*p)))
    return out


def wpct(value, weight, q):
    order = np.argsort(value)
    v, c = np.asarray(value)[order], np.cumsum(np.asarray(weight)[order])
    return float(np.interp(q / 100.0 * c[-1], c, v))


A = pos[tri]
area = 0.5 * np.linalg.norm(np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]), axis=1)
probes = np.concatenate([A.mean(1, keepdims=True), (A + np.roll(A, -1, axis=1)) * 0.5], axis=1)
flat = probes.reshape(-1, 3)

# The triangle list carries no face index.  A vertex that really sits on its own face is
# near it on at least one surface, so taking the minimum over every face is the honest
# reading: a vertex displaced off the part stays far from all of them.
near = np.full(len(flat), np.inf)
for surf, _bounds, _rev, _loops, _sides in faces:
    near = np.minimum(near, gap(surf, flat))
per = near.reshape(len(tri), 4).max(1)

print("gates  tris %d  area %.2f m2" % (len(per), area.sum() / 1e6))
print("  p50 %.3f  p90 %.3f  p99 %.3f  max %.3f mm"
      % tuple(np.percentile(per, [50, 90, 99, 100])))
print("  by area: p50 %.3f  p90 %.3f  p99 %.3f mm"
      % tuple(wpct(per, area, q) for q in (50, 90, 99)))
for lo in (0.1, 0.5, 1.0, 2.0):
    m = per > lo
    print("  over %.1f mm: %4d tris  %5.1f%% of area" % (lo, m.sum(), 100 * area[m].sum() / area.sum()))
