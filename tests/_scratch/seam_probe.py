"""Why a curved face refuses the iso grid: dump loops, pcurves and UV bounds."""
import sys

sys.path.insert(0, "app")
import numpy as np

from forgebridge import cad_cells as C
from forgebridge.cad_source import read_step
from OCP.BRepAdaptor import BRepAdaptor_Curve2d, BRepAdaptor_Surface
from OCP.BRepTools import BRepTools
from OCP.TDF import TDF_LabelSequence
from OCP.TopAbs import TopAbs_FACE
from OCP.TopoDS import TopoDS
from OCP.XCAFDoc import XCAFDoc_DocumentTool

WANT = tuple(int(v) for v in sys.argv[2:]) or (2, 3, 38, 398)
TYPES = {0: "line", 1: "circle", 2: "ellipse", 3: "hyperbola", 4: "parabola",
         5: "bezier", 6: "bspline", 7: "other"}

doc, _ = read_step(sys.argv[1], lambda *a, **k: None)
tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
roots = TDF_LabelSequence()
tool.GetFreeShapes(roots)
shape = tool.GetShape_s(roots.Value(1))

for i, f in enumerate(C._children(shape, TopAbs_FACE, TopoDS.Face_s), 1):
    if i not in WANT:
        continue
    surf = BRepAdaptor_Surface(f)
    face = TopoDS.Face_s(f.Oriented(C.TopAbs_FORWARD))
    bounds = BRepTools.UVBounds_s(face)
    edges = C.TopTools_IndexedMapOfShape()
    loops = C._face_loops(face, edges)
    print(
        "face %d surface %s uv %s loops %d sizes %s periodic %s/%s"
        % (
            i,
            TYPES.get(int(surf.GetType()), int(surf.GetType())),
            np.round(np.asarray(bounds).reshape(2, 2), 3).tolist(),
            len(loops),
            [len(l) for l in loops],
            surf.IsUPeriodic(),
            surf.IsVPeriodic(),
        )
    )
    for j, loop in enumerate(loops):
        print("  loop %d" % j)
        for key, rev in loop:
            edge = TopoDS.Edge_s(edges.FindKey(key))
            oriented = TopoDS.Edge_s(
                edge.Oriented(C.TopAbs_REVERSED if rev else C.TopAbs_FORWARD)
            )
            pc = BRepAdaptor_Curve2d(oriented, face)
            a, b = pc.FirstParameter(), pc.LastParameter()
            ends = np.array([pc.Value(t).Coord() for t in (a, b)])
            mid = np.array([pc.Value(0.5 * (a + b)).Coord()])
            print(
                "    edge %s rev %s deg %s pcurve %s u[%.3f %.3f] from %s via %s to %s"
                % (
                    TYPES.get(int(pc.GetType()), int(pc.GetType())),
                    rev,
                    bool(C.BRep_Tool.Degenerated_s(edge)),
                    TYPES.get(int(pc.GetType()), "?"),
                    a,
                    b,
                    np.round(ends[0], 3).tolist(),
                    np.round(mid[0], 3).tolist(),
                    np.round(ends[1], 3).tolist(),
                )
            )
