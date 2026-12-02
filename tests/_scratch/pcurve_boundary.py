"""Does the pcurve-face mesh keep the boundary unsplit, and where do nodes sit?"""
import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app"); sys.path.insert(0, "tests/_scratch")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRep import BRep_Tool
from OCP.Geom2d import Geom2d_Line
from OCP.TopLoc import TopLoc_Location
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.gp import gp_Dir2d, gp_Pnt2d

IDENT, FI = 9, 24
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
rings = [np.asarray(r, float) for r in C._surface_uv(surf, bounds, chains)]
surface = surf.Surface().Surface()
ring = rings[0]
ring = ring[np.linalg.norm(np.roll(ring, -1, axis=0) - ring, axis=1) > 1e-9]
wire = BRepBuilderAPI_MakeWire()
for (u0, v0), (u1, v1) in zip(ring, np.roll(ring, -1, axis=0)):
    du, dv = u1 - u0, v1 - v0
    span = float(np.hypot(du, dv))
    line = Geom2d_Line(gp_Pnt2d(u0, v0), gp_Dir2d(du / span, dv / span))
    wire.Add(BRepBuilderAPI_MakeEdge(line, surface, 0.0, span).Edge())
face = BRepBuilderAPI_MakeFace(surface, wire.Wire(), True).Face()

for step, ang in ((40.0, 0.5), (40.0, 1.0), (20.0, 1.0)):
    BRepMesh_IncrementalMesh(face, step, False, ang, False)
    tri = BRep_Tool.Triangulation_s(face, TopLoc_Location())
    uv = np.array([tri.UVNode(i).Coord() for i in range(1, tri.NbNodes() + 1)])
    gap = C._ring_gap(uv, [ring])
    on = gap < 1e-9
    vert = np.array([np.min(np.linalg.norm(ring - p, axis=1)) for p in uv]) < 1e-9
    print("step %4.1f ang %.1f: %3d nodes, %4d tris, nodes on the ring %d (of which ring vertices %d)"
          % (step, ang, len(uv), tri.NbTriangles(), on.sum(), (on & vert).sum()))
