import sys
sys.path.insert(0, "app"); sys.path.insert(0, "tests/_scratch")
import numpy as np
import arc_recursion as ar
from forgebridge import cad_cells as cc
from OCP.STEPControl import STEPControl_Reader

region = ar.load(288)
allp = np.vstack([r["pts"] for r in region])
print("model region bbox u %.3f..%.3f  v %.3f..%.3f  rings %d"
      % (allp[:,0].min(), allp[:,0].max(), allp[:,1].min(), allp[:,1].max(), len(region)))

reader = STEPControl_Reader(); reader.ReadFile("D:/moi_capture/p04.stp"); reader.TransferRoots()
entries, _ = cc._faces(reader.OneShape(), tolerant=True)
surf = entries[288][0]
u, v, org = cc._paving_axes(surf)
print("axes u %s v %s origin %s" % (np.round(u,3), np.round(v,3), np.round(org,3)))
uv = cc._plane_uv(surf, np.array([[382.0, 56.0, 0.0]]))
print("plane_uv(382,56) = %s" % np.round(uv,3))
