import json, sys
sys.path.insert(0,"tests"); sys.path.insert(0,"app")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.TopoDS import TopoDS
from OCP.GeomAPI import GeomAPI_ProjectPointOnCurve
from OCP.gp import gp_Pnt

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc,label = cad_source.read_definition(STORE/"9.xbf")
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces,edges = C._faces(shape, tolerant=True)
counts,est = C._grid_counts(faces,edges,(12.0,0.0,35.0),480000,{})
V,F=[],[]
for line in open("D:/moi_capture/_oracle/hull4_moi.obj",encoding="utf-8",errors="ignore"):
    if line.startswith("v "): V.append([float(x) for x in line.split()[1:4]])
    elif line.startswith("f "): F.append([int(t.split("/")[0])-1 for t in line.split()[1:]])
V=np.array(V); V=np.stack([V[:,0],-V[:,2],V[:,1]],axis=1)
owner=np.array(json.loads(Path("tests/_scratch/_out/moi_owner.json").read_text())["owner"])
claim={}
for i,f in enumerate(F):
    for vi in f: claim.setdefault(int(vi),set()).add(int(owner[i]))

users={}
for ti,(surf,bounds,rev,loops,sides) in enumerate(faces):
    keys=set()
    if sides:
        for pair in ((2,3),(0,1)):
            for side in pair:
                for key,_ in sides[side]["segs"]: keys.add(key)
    else:
        for loop in loops or ():
            for key,_ in loop: keys.add(key)
    for key in keys: users.setdefault(key,[]).append(ti)

for fi in (11,14):
    surf,bounds,rev,loops,sides=faces[fi-1]
    print("== face",fi,"sides",{k:(v["cells"],v["pole"],[kk for kk,_ in v["segs"]]) for k,v in sides.items()})
    for side in (2,3):
        for key,_ in sides[side]["segs"]:
            edge=edges.FindKey(key)
            curve=BRepAdaptor_Curve(TopoDS.Edge_s(edge))
            geo=curve.Curve().Curve(); f0,f1=curve.FirstParameter(),curve.LastParameter()
            sel=np.where((owner>=0))[0]
            verts=set(int(v) for i in sel for v in F[i])
            on=[]
            for vi in verts:
                pr=GeomAPI_ProjectPointOnCurve(gp_Pnt(*V[vi]),geo,f0,f1)
                if pr.NbPoints() and pr.LowerDistance()<=0.05: on.append(vi)
            faces_on=sorted({f for vi in on for f in claim.get(vi,())})
            other=[t+1 for t in users.get(key,[]) if t+1!=fi]
            print("   side %d edge %d  moi verts on edge %d  claimed by faces %s  topo users %s"
                  %(side,key,len(on),faces_on,other))
            print("      our samples on this edge %d"%(counts.get(key,0)+1))
