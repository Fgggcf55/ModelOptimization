"""Where does the pcurve face leak outside the uv domain?"""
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
step = np.linalg.norm(np.roll(ring, -1, axis=0) - ring, axis=1)
ring = ring[step > 1e-9]
wire = BRepBuilderAPI_MakeWire()
for (u0, v0), (u1, v1) in zip(ring, np.roll(ring, -1, axis=0)):
    du, dv = u1 - u0, v1 - v0
    span = float(np.hypot(du, dv))
    line = Geom2d_Line(gp_Pnt2d(u0, v0), gp_Dir2d(du / span, dv / span))
    wire.Add(BRepBuilderAPI_MakeEdge(line, surface, 0.0, span).Edge())
face = BRepBuilderAPI_MakeFace(surface, wire.Wire(), True).Face()
BRepMesh_IncrementalMesh(face, 2.0, False, 0.5, False)
tri = BRep_Tool.Triangulation_s(face, TopLoc_Location())
uv = np.array([tri.UVNode(i).Coord() for i in range(1, tri.NbNodes() + 1)])
T = np.array([tri.Triangle(i).Get() for i in range(1, tri.NbTriangles() + 1)]) - 1
inside = C._inside_rings(uv, rings)
print("nodes %d, outside %d" % (len(uv), (~inside).sum()))
out = uv[~inside]
print("outside bbox %s" % np.round([out.min(0), out.max(0)], 4).tolist())
print("domain bbox %s" % np.round([np.vstack(rings).min(0), np.vstack(rings).max(0)], 4).tolist())
centre = uv[T].mean(1)
keep = C._inside_rings(centre, rings)
A = uv[T]
signed = 0.5 * ((A[:, 1, 0] - A[:, 0, 0]) * (A[:, 2, 1] - A[:, 0, 1])
                - (A[:, 2, 0] - A[:, 0, 0]) * (A[:, 1, 1] - A[:, 0, 1]))
print("triangles %d, keep %d, dropped area %.5f (kept %.5f)"
      % (len(T), keep.sum(), abs(signed[~keep]).sum(), abs(signed[keep]).sum()))
print("shoelace of ring %.5f" % abs(0.5 * np.sum(ring[:, 0] * np.roll(ring, -1, axis=0)[:, 1]
                                                - np.roll(ring, -1, axis=0)[:, 0] * ring[:, 1])))
# how many dropped triangles have all three nodes outside?
allout = (~inside)[T].all(axis=1)
print("dropped with all nodes outside: %d of %d" % ((allout & ~keep).sum(), (~keep).sum()))
