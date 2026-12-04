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
for fi in (11,):
    surf,bounds,rev,loops,sides=faces[fi-1]
    print("face",fi)
    for u in (0.0,0.05,0.2,0.4,0.6,0.75,0.8,0.85,0.9,0.95,1.0):
        vs=np.linspace(0,1,7)
        p,nrm,g,sp=C._surface_points(surf,np.full_like(vs,u),vs,False,report=True)
        tw=np.rad2deg(C._turn(nrm)).sum()
        # cell dimensions at this u
        print("  u=%.2f  roll across v %.2f deg   v-length %.1f mm  widths %s"%(u,tw,np.linalg.norm(p[-1]-p[0]),np.round(sp[:,1],1)))
