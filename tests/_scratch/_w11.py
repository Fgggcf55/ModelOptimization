import sys
sys.path.insert(0,"tests"); sys.path.insert(0,"app")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc,label = cad_source.read_definition(STORE/"9.xbf")
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces,edges = C._faces(shape, tolerant=True)
for fi in (11,14):
    surf,bounds,rev,loops,sides = faces[fi-1]
    print("face",fi,"bounds",np.round(bounds,4))
    for f in (0.0,0.1,0.25,0.5,0.75,0.9,1.0):
        w = C._transverse(surf,bounds,0,f)
        print("   u=%.2f  transverse mm: med %.3f  min %.3f  max %.3f"%(f,np.median(w),w.min(),w.max()))
    # sag of first cell along midline: sample 21 points in u[0,1/8], distance to chord
    curve,a,b = C._iso(surf,bounds,0,0.5)
    ts = np.linspace(a,a+(b-a)/8,41)
    p = np.array([list(curve.Value(float(t)).Coord()) for t in ts])
    d = p[-1]-p[0]; L=np.linalg.norm(d); n=d/L
    off = p-p[0]
    perp = off - np.outer(off@n,n)
    print("   first cell: chord %.1f mm, max off-chord %.3f mm"%(L,np.linalg.norm(perp,axis=1).max()))
