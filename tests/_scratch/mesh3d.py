"""Can OCC itself mesh face 24 as a real 3D trimmed face with a fine deflection?

    python tests/_scratch/mesh3d.py [def] [face] [deflection]

The uv path hands the parameter rectangle to BRepMesh, and a plane has no sag, so
it returns the boundary only.  Built as a 3D face, the deflection has something
to bite on: this checks the node count, whether every boundary sample survives,
and the distance of the result from the surface.
"""
import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app"); sys.path.insert(0, "tests/_scratch")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRep import BRep_Tool
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.gp import gp_Pnt

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
FI = int(sys.argv[2]) if len(sys.argv) > 2 else 24
STEP = float(sys.argv[3]) if len(sys.argv) > 3 else 1.0
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})
samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}

surf, bounds, rev, loops, sides = faces[FI - 1]
chains = []
for loop in loops:
    pieces = [samples[k][::-1] if r else samples[k] for k, r in loop]
    chains.append(np.vstack([q if not j else q[1:] for j, q in enumerate(pieces)]))
exact = np.vstack(chains)
print("boundary points %d" % len(exact))

for step in (STEP,):
    wire = BRepBuilderAPI_MakePolygon()
    for p in exact:
        wire.Add(gp_Pnt(*map(float, p)))
    wire.Close()
    print("  wire done %s, closed %s" % (wire.IsDone(), wire.Wire().Closed()))
    srf = surf.Surface().Surface() if isinstance(surf, BRepAdaptor_Surface) else surf
    mk = BRepBuilderAPI_MakeFace(srf, wire.Wire(), True)
    print("  face done %s" % mk.IsDone())
    if not mk.IsDone():
        continue
    face = mk.Face()
    BRepMesh_IncrementalMesh(face, step, False, 1.0, True)
    loc = TopLoc_Location()
    tri = BRep_Tool.Triangulation_s(face, loc)
    if tri is None:
        print("  no triangulation")
        continue
    print("  step %.2f -> %d nodes, %d triangles, defl %.3f"
          % (step, tri.NbNodes(), tri.NbTriangles(), tri.Deflection()))
    V = np.array([tri.Node(i).Coord() for i in range(1, tri.NbNodes() + 1)])
    T = np.array([tri.Triangle(i).Get() for i in range(1, tri.NbTriangles() + 1)]) - 1
    # every boundary sample must still be a node
    keep = np.zeros(len(exact), bool)
    for i, p in enumerate(exact):
        keep[i] = np.min(np.linalg.norm(V - p, axis=1)) < 1e-3
    print("  boundary samples kept %d / %d" % (keep.sum(), len(exact)))
    A = V[T]
    probes = np.concatenate([A.mean(1, keepdims=True), (A + np.roll(A, -1, axis=1)) * 0.5], axis=1)
    d = np.empty(len(probes.ravel()) // 3)
    for i, p in enumerate(probes.reshape(-1, 3)):
        pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), srf)
        d[i] = pr.LowerDistance() if pr.NbPoints() else 1e9
    per = d.reshape(len(T), -1).max(1)
    area = 0.5 * np.linalg.norm(np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]), axis=1)
    print("  deviation mm: p50 %.2f p90 %.2f p99 %.2f max %.2f   area %.3f m2"
          % (*np.percentile(per, [50, 90, 99, 100]), area.sum() / 1e6))
