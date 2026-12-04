import sys
sys.path.insert(0,"tests"); sys.path.insert(0,"app")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
doc,label = cad_source.read_definition(Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")/"9.xbf")
sh = XCAFDoc_ShapeTool.GetShape_s(label)
faces,_ = C._faces(sh, tolerant=True)
surf,bounds,rev,loops,sides = faces[10]
curve,a,b = C._iso(surf,bounds,0,0.5)
for n in (8,9,10):
    print("n=%2d %s"%(n," ".join("%.5f"%x for x in C._parameters(curve,n,a,b))))
print("moi  " + " ".join("%.5f"%x for x in [0.0,0.12462,0.24963,0.36811,0.47610,0.57996,0.68433,0.78951]))
