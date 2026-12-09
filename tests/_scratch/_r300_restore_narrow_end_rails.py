"""Preserve the true short CAD edge of a tapered band and carry its wide-edge stations across."""
import argparse
from pathlib import Path

import numpy as np
from OCP.BRep import BRep_Tool
from OCP.TopExp import TopExp
from OCP.TopTools import TopTools_IndexedMapOfShape
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.TopoDS import TopoDS
from OCP.GCPnts import GCPnts_AbscissaPoint

import _r196_trim_grid as grid
from _r201_seams import verify
from _r220_boundary_strips import boundary, boundary_incidence
from _r230_root_strips import export_and_compare, load_prior
from _r251_native_long_rail import monotone_rail


def native_curve(key):
    return BRepAdaptor_Curve(TopoDS.Edge_s(grid.edges.FindKey(key)))


def layout(points, rows, owners, face, corner_cache, native_vertices):
    surf,bounds,_,loops,_=grid.faces[face-1]
    loop,=loops
    assert len(loop)==4
    curves=[native_curve(key) for key,_ in loop]
    lengths=[GCPnts_AbscissaPoint.Length_s(c) for c in curves]
    narrow=int(np.argmin(lengths))
    wide=(narrow+2)%4
    assert 0<lengths[narrow]<.001*lengths[wide]
    group=[r for r,o in zip(rows,owners) if o+1==face]
    xyz=np.asarray(points)
    key,reverse=loop[wide]
    chain,_,_=monotone_rail(xyz,group,key,curves[wide])
    if reverse:
        chain=chain[::-1]
    uv,=grid.C._surface_uv(surf,bounds,[xyz[chain]])
    axis=int(np.argmax(abs((np.asarray(uv[-1])-uv[0])/np.subtract(bounds[1::2],bounds[::2]))))
    us=np.asarray(uv)[:,axis]
    fraction=(us-us[0])/(us[-1]-us[0])
    assert np.all(np.diff(fraction)>0)
    curve=curves[narrow]
    t0,t1=curve.FirstParameter(),curve.LastParameter()
    if not loop[narrow][1]:
        t0,t1=t1,t0
    occupied=np.unique(np.concatenate(group))
    tips=[]
    for k,frac in enumerate(fraction):
        t=t0+frac*(t1-t0)
        point=np.asarray(curve.Value(float(t)).Coord())
        if k in (0,len(fraction)-1):
            # A native vertex shared by two CAD faces must have one FBX index.
            edge=TopoDS.Edge_s(grid.edges.FindKey(loop[narrow][0]))
            vertices=(TopExp.FirstVertex_s(edge),TopExp.LastVertex_s(edge))
            corner=min(vertices,key=lambda v:np.linalg.norm(np.asarray(BRep_Tool.Pnt_s(v).Coord())-point))
            corner_key=native_vertices.Add(corner)
            vertex=corner_cache.get(corner_key)
            if vertex is None:
                nearest=occupied[np.argmin(np.linalg.norm(xyz[occupied]-point,axis=1))]
                if np.linalg.norm(xyz[nearest]-point)<.0005:
                    vertex=int(nearest)
                else:
                    neighbors={face}
                    for j in (narrow-1,(narrow+1)%4):
                        adjacent=loop[j][0]
                        neighbors.update(i for i,info in enumerate(grid.faces,1)
                                         if any(key==adjacent for wire in info[3] for key,_ in wire))
                    active=np.unique(np.concatenate([r for r,o in zip(rows,owners) if o+1 in neighbors]))
                    existing=active[np.linalg.norm(xyz[active]-point,axis=1)<.0005]
                    vertex=min(existing,key=lambda i:np.linalg.norm(xyz[i]-point)) if len(existing) else len(points)
                    if vertex==len(points):
                        points.append(point)
                corner_cache[corner_key]=vertex
        else:
            vertex=len(points)
            points.append(point)
        tips.append(vertex)
    assert len(set(tips))==len(tips)
    result=[[a,b,d,c] for a,b,c,d in zip(chain[:-1],chain[1:],tips[:-1],tips[1:],strict=True)]
    if (chain[0],chain[1]) not in boundary(group):
        result=[r[::-1] for r in result]
    assert all((a,b) in boundary(group) for a,b in boundary(result) if a in chain and b in chain)
    print(f'Face {face}: short CAD edge {loop[narrow][0]} length {lengths[narrow]:.6f} mm; '
          f'{len(group)} polygons -> {len(result)} quads; former tip now {len(tips)} controls')
    return result


def run(prior,output,round_number=300):
    xyz,rows,owners=load_prior(prior)
    points=list(xyz)
    corners={}
    faces=(13,14,18,19)
    native_vertices=TopTools_IndexedMapOfShape()
    patches={f:layout(points,rows,owners,f,corners,native_vertices) for f in faces}
    result=[]
    labels=[]
    for r,o in zip(rows,owners,strict=True):
        group=patches.pop(o+1,[]) if o+1 in faces else [r]
        result.extend(group)
        labels.extend([o]*len(group))
    points=np.asarray(points)
    updated=np.asarray(labels)
    expected={}
    for key,pair in ((31,(13,14)),(48,(18,19))):
        group=[r for r,o in zip(result,updated) if o+1==pair[0]]
        chain,_,_=monotone_rail(points,group,key,native_curve(key))
        expected[key]=set(pair),points[chain]
    verify(result,points,updated,expected)
    print(f'{len(points)-len(xyz)} new CAD boundary points, 0 moved control points')
    export_and_compare(output,prior,round_number,points,result,updated,[xyz[r] for r in rows],owners,expected,
                       score_faces=(13,14,18,19,10,3,6),patch_faces=faces,error_face=13)
    path=output/f'hull4-r{round_number}-ngons.fbx'
    for f in range(1,len(grid.faces)+1):
        if f not in faces:
            assert boundary_incidence(prior,owners,f)==boundary_incidence(path,updated,f),f
    print('Verified unrelated 27 face boundaries and both shared taper edges')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('prior',type=Path)
    args=parser.parse_args()
    run(args.prior,args.output)
