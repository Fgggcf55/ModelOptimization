"""Mesh face 24 as a real 3D face after dropping its duplicate samples."""
import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app"); sys.path.insert(0, "tests/_scratch")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRep import BRep_Tool
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.TopLoc import TopLoc_Location
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.gp import gp_Pnt

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
FI = int(sys.argv[2]) if len(sys.argv) > 2 else 24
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
keep = np.concatenate([[True], np.linalg.norm(np.diff(exact, axis=0), axis=1) > 1e-6])
exact = exact[keep]
print("chain pts %d after dedupe, min seg %.4f" % (len(exact), np.linalg.norm(np.diff(exact, axis=0), axis=1).min()))

srf = surf.Surface().Surface()
wire = BRepBuilderAPI_MakePolygon()
for p in exact:
    wire.Add(gp_Pnt(*map(float, p)))
wire.Close()
mk = BRepBuilderAPI_MakeFace(srf, wire.Wire(), True)
face = mk.Face()
print("face done %s valid %s" % (mk.IsDone(), BRepCheck_Analyzer(face).IsValid()))

for defl in (5.0, 2.0, 1.0, 0.5):
    BRepMesh_IncrementalMesh(face, defl, False, 0.5, False)
    loc = TopLoc_Location()
    tri = BRep_Tool.Triangulation_s(face, loc)
    if tri is None:
        print("  defl %5.2f -> none" % defl)
        continue
    V = np.array([tri.Node(i).Coord() for i in range(1, tri.NbNodes() + 1)])
    if not len(V):
        print("  defl %5.2f -> %d nodes" % (defl, tri.NbNodes()))
        continue
    T = np.array([tri.Triangle(i).Get() for i in range(1, tri.NbTriangles() + 1)]) - 1
    near = np.array([np.min(np.linalg.norm(V - p, axis=1)) for p in exact])
    A = V[T]
    probes = np.concatenate([A.mean(1, keepdims=True), (A + np.roll(A, -1, axis=1)) * 0.5], axis=1)
    d = np.empty(len(probes.ravel()) // 3)
    for i, p in enumerate(probes.reshape(-1, 3)):
        pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), srf)
        d[i] = pr.LowerDistance() if pr.NbPoints() else 1e9
    per = d.reshape(len(T), -1).max(1)
    print("  defl %5.2f -> %4d n / %5d t  boundary kept %3d/%3d  dev p50 %.2f p90 %.2f max %.2f"
          % (defl, tri.NbNodes(), tri.NbTriangles(), (near < 1e-3).sum(), len(exact),
             *np.percentile(per, [50, 90, 100])))
