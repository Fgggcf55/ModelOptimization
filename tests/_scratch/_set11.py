import json, sys
sys.path.insert(0,"tests"); sys.path.insert(0,"app")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.TopoDS import TopoDS
from OCP.GeomAPI import GeomAPI_ProjectPointOnCurve, GeomAPI_ProjectPointOnSurf
from OCP.gp import gp_Pnt

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc,label = cad_source.read_definition(STORE/"9.xbf")
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces,edges = C._faces(shape, tolerant=True)
V,F=[],[]
for line in open("D:/moi_capture/_oracle/hull4_moi.obj",encoding="utf-8",errors="ignore"):
    if line.startswith("v "): V.append([float(x) for x in line.split()[1:4]])
    elif line.startswith("f "): F.append([int(t.split("/")[0])-1 for t in line.split()[1:]])
V=np.array(V); V=np.stack([V[:,0],-V[:,2],V[:,1]],axis=1)
owner=np.array(json.loads(Path("tests/_scratch/_out/moi_owner.json").read_text())["owner"])

for fi,side,key in ((11,2,21),(11,3,23),(16,2,None)):
    surf,bounds,rev,loops,sides=faces[fi-1]
    if key is None:
        key=sides[side]["segs"][0][0]
    edge=edges.FindKey(key)
    curve=BRepAdaptor_Curve(TopoDS.Edge_s(edge)); geo=curve.Curve().Curve()
    f0,f1=curve.FirstParameter(),curve.LastParameter()
    # all MoI verts on the edge curve, with their owning faces
    on=[]
    verts=sorted({int(v) for i in np.where(owner>=0)[0] for v in F[i]})
    for vi in verts:
        pr=GeomAPI_ProjectPointOnCurve(gp_Pnt(*V[vi]),geo,f0,f1)
        if pr.NbPoints() and pr.LowerDistance()<=0.05:
            on.append((float(pr.LowerDistanceParameter()),vi))
    on.sort()
    print("face %d side %d edge %d: %d moi verts on the edge"%(fi,side,key,len(on)))
    # this face's own vertices, and whether each is in that set
    pts=np.unique(np.round(np.concatenate([V[F[i]] for i in np.where(owner==fi-1)[0]]),6),axis=0)
    hit=0
    for p in pts:
        d=np.linalg.norm(V[[vi for _,vi in on]]-p,axis=1).min()
        if d<=0.05: hit+=1
    print("   face's %d verts, %d of them inside the edge set (%.0f%%)"%(len(pts),hit,100.0*hit/len(pts)))
    # arc positions of the edge set, and of this face's verts on the edge
    L=[]
    import math
    for t,vi in on: L.append((t,vi))
    print("   edge set arc params (first 24):"," ".join("%.4f"%t for t,_ in L[:24]))
