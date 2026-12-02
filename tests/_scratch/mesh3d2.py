"""Why does the 3D face of 24 not mesh?  Dedupe, check validity, sweep the knobs."""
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
gap = np.linalg.norm(np.roll(exact, -1, axis=0) - exact, axis=1)
print("chain pts %d  min seg %.3e  segs < 1e-3: %d" % (len(exact), gap.min(), (gap < 1e-3).sum()))

for shift in (0, 1):
    pts = exact[shift:]
    wire = BRepBuilderAPI_MakePolygon()
    for p in np.vstack([pts, pts[:1]]):
        wire.Add(gp_Pnt(*map(float, p)))
    print("shift %d: done %s closed %s edges %d" % (shift, wire.IsDone(), wire.Wire().Closed(), wire.Edges().Size()))
    srf = surf.Surface().Surface()
    mk = BRepBuilderAPI_MakeFace(srf, wire.Wire(), True)
    face = mk.Face()
    print("  face done %s valid %s" % (mk.IsDone(), BRepCheck_Analyzer(face).IsValid()))
    for defl in (10.0, 2.0, 0.5):
        BRepMesh_IncrementalMesh(face, defl, False, 0.5, False)
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation_s(face, loc)
        print("  defl %5.1f -> %s" % (defl, "none" if tri is None else "%d n / %d t" % (tri.NbNodes(), tri.NbTriangles())))
