"""What is face 24's true area, and what does each mesh path cover?"""
import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app"); sys.path.insert(0, "tests/_scratch")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.TopoDS import TopoDS
from OCP.XCAFDoc import XCAFDoc_ShapeTool

IDENT = 9
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})
samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}

# every topological face of the solid, in order, with its true area
from OCP.TopExp import TopExp_Explorer
from OCP.TopAbs import TopAbs_ShapeEnum
it = TopExp_Explorer(shape, TopAbs_ShapeEnum.TopAbs_FACE)
areas = []
while it.More():
    props = GProp_GProps()
    BRepGProp.SurfaceProperties_s(it.Current(), props)
    areas.append(props.Mass())
    it.Next()
print("topological faces %d" % len(areas))
for i in (23, 24):
    print("  face %d true area %.4f m2" % (i + 1, areas[i] / 1e6))

for fi in (24, 25):
    surf, bounds, rev, loops, sides = faces[fi - 1]
    p, t, n = C._trim_mesh(surf, bounds, rev, loops, samples)
    p = np.asarray(p, float)
    A = p[t]
    area = 0.5 * np.linalg.norm(np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]), axis=1)
    print("  our trim mesh face %d: %.4f m2, %d tris" % (fi, area.sum() / 1e6, len(t)))
