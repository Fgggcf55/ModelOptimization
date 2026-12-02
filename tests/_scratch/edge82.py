"""Is a one-chord edge really straight?  Face 24's 3386 mm edge 82 sags 63 mm."""
import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app"); sys.path.insert(0, "tests/_scratch")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.GCPnts import GCPnts_AbscissaPoint
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.TopoDS import TopoDS

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
KEYS = [int(x) for x in sys.argv[2:]] or [82, 73, 75, 86]
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})

for key in KEYS:
    e = TopoDS.Edge_s(edges.FindKey(key))
    cv = BRepAdaptor_Curve(e)
    length = GCPnts_AbscissaPoint.Length_s(cv)
    a, b = cv.FirstParameter(), cv.LastParameter()
    dense = np.array([cv.Value(a + (b - a) * s).Coord() for s in np.linspace(0, 1, 201)])
    chord = np.linalg.norm(dense[-1] - dense[0])
    sag = float(np.max(np.linalg.norm(dense - (dense[0] + dense[-1]) * 0.5, axis=1)
                       - chord / 2))
    # real distance from the chord line
    d = dense[-1] - dense[0]
    t = np.clip(((dense - dense[0]) @ d) / (d @ d), 0, 1)
    off = np.linalg.norm(dense - (dense[0] + t[:, None] * d), axis=1)
    print("edge %4d  cells %3d  length %8.1f mm  chord %8.1f  bow %6.2f mm  bend %.1f deg"
          % (key, counts[key] - 1, length, chord, off.max(),
             np.degrees(np.arccos(np.clip(np.dot(
                 (dense[1] - dense[0]) / np.linalg.norm(dense[1] - dense[0]),
                 (dense[-1] - dense[-2]) / np.linalg.norm(dense[-1] - dense[-2])), -1, 1)))))
    n = counts[key]
    pts = C._edge_samples(e, n, None)
    if n > 1:
        seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
        print("        samples %d -> chord p50 %.1f max %.1f mm" % (n, np.median(seg), seg.max()))
