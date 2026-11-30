"""Why the rims of a full-revolution band share no u: dump their u sets."""
import sys

sys.path.insert(0, "app")
import numpy as np

from forgebridge import cad_cells as C
from forgebridge.cad_source import read_step
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepTools import BRepTools
from OCP.TDF import TDF_LabelSequence
from OCP.TopAbs import TopAbs_FACE
from OCP.TopoDS import TopoDS
from OCP.XCAFDoc import XCAFDoc_DocumentTool

WANT = tuple(int(v) for v in sys.argv[2:]) or (2, 3, 38, 398)

doc, _ = read_step(sys.argv[1], lambda *a, **k: None)
tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
roots = TDF_LabelSequence()
tool.GetFreeShapes(roots)
shape = tool.GetShape_s(roots.Value(1))

samples = C._edge_samples_dict(shape) if hasattr(C, "_edge_samples_dict") else None
for i, f in enumerate(C._children(shape, TopAbs_FACE, TopoDS.Face_s), 1):
    if i not in WANT:
        continue
    surf = BRepAdaptor_Surface(f)
    face = TopoDS.Face_s(f.Oriented(C.TopAbs_FORWARD))
    bounds = BRepTools.UVBounds_s(face)
    edges = C.TopTools_IndexedMapOfShape()
    loops = C._face_loops(face, edges)
    per_edge = {}
    for loop in loops:
        for key, rev in loop:
            edge = TopoDS.Edge_s(edges.FindKey(key))
            edge = TopoDS.Edge_s(
                edge.Oriented(C.TopAbs_REVERSED if rev else C.TopAbs_FORWARD)
            )
            per_edge[key] = C._edge_samples(edge, 24)
    chains = []
    for loop in loops:
        pieces = [per_edge[k][::-1] if rev else per_edge[k] for k, rev in loop]
        chains.append(np.vstack([p if not n else p[1:] for n, p in enumerate(pieces)]))
    rings = [np.asarray(r, dtype=float) for r in C._surface_uv(surf, bounds, chains)]
    print("face %d uv %s rings %s" % (i, np.round(np.asarray(bounds).reshape(2, 2), 3).tolist(),
                                      [len(r) for r in rings]))
    for r in rings:
        u = np.unique(np.round(r[:, 0], 6))
        print("   u count %d  span %.3f..%.3f  step %s"
              % (len(u), u[0], u[-1],
                 np.round(np.unique(np.round(np.diff(u), 5)), 5)[:6].tolist()))
        print("   u head %s" % np.round(u[:8], 4).tolist())
    if len(rings) == 1:
        # report the two rims separately: split at the vertical sides
        r = rings[0]
        follow = np.roll(r, -1, axis=0)
        vertical = (np.abs(follow[:, 0] - r[:, 0]) <= 1e-6) & (
            np.abs(follow[:, 1] - r[:, 1]) > 1e-9
        )
        print("   vertical joins at %s" % np.flatnonzero(vertical).tolist())
