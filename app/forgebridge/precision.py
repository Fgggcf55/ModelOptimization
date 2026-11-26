"""Conservative repair of triangles lost by float32 metre export.

Interior flips preserve every node, UV, normal and CAD boundary index. Candidates
must retain the two-triangle UV domain and pass geometric (not shading-normal)
orientation and sampled trimmed-CAD distance checks. No vertex weld or blind
triangle removal is performed here. Exported GLB still needs its own audit.
"""
from collections import Counter
import math
import time
import numpy as np
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
from OCP.BRepClass import BRepClass_FaceClassifier
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.ElSLib import ElSLib
from OCP.Geom import Geom_ConicalSurface
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.GeomLProp import GeomLProp_SLProps
from OCP.TopAbs import TopAbs_FACE, TopAbs_FORWARD, TopAbs_IN, TopAbs_ON
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS
from OCP.gp import gp_Pnt, gp_Pnt2d
from .repair import _distance_to_triangles
from .triangulation_update import replace_triangle_indices


def face_list(shape):
    result=[]; it=TopExp_Explorer(shape,TopAbs_FACE)
    while it.More():
        result.append(TopoDS.Face_s(it.Current())); it.Next()
    return result


def triangle_indices(tri):
    return np.array([tri.Triangle(i).Get() for i in range(1,tri.NbTriangles()+1)],dtype=np.int64)-1


def local_nodes(tri):
    return np.array([tri.Node(i).Coord() for i in range(1,tri.NbNodes()+1)],dtype=float)


def quantized_nodes(tri,location,unit_scale=.001):
    """Simulate POSITION conversion; output coordinates remain in source mm."""
    if not math.isfinite(unit_scale) or unit_scale<=0:raise ValueError('Invalid export unit scale')
    xyz=np.array([tri.Node(i).Transformed(location.Transformation()).Coord() for i in range(1,tri.NbNodes()+1)],dtype=float)
    return (xyz*unit_scale).astype(np.float32).astype(float)*(1.0/unit_scale)


def crosses(vertices,indices):
    p=vertices[indices]
    return np.cross(p[:,1]-p[:,0],p[:,2]-p[:,0])


def zero_indices(vertices,indices):
    return np.flatnonzero(np.all(crosses(vertices,indices)==0.,axis=1))


def count_float32_zeros(faces,unit_scale=.001):
    records=[]
    for fi,face in enumerate(faces):
        loc=TopLoc_Location();tri=BRep_Tool.Triangulation_s(face,loc)
        if tri is None or tri.NbTriangles()==0:continue
        t=triangle_indices(tri);bad=zero_indices(quantized_nodes(tri,loc,unit_scale),t)
        if len(bad):records.append(dict(face_index=fi,triangle_indices=bad.tolist(),count=len(bad)))
    return sum(r['count'] for r in records),records


def boundary_signature(indices):
    counts=Counter(tuple(sorted((int(t[k]),int(t[(k+1)%3])))) for t in indices for k in range(3))
    return sorted((e,n) for e,n in counts.items() if n!=2)


def _signed_uv_areas(uv,indices):
    p=uv[indices];a=p[:,1]-p[:,0];b=p[:,2]-p[:,0]
    return a[:,0]*b[:,1]-a[:,1]*b[:,0]


def _same_uv_patch(uv,old,new):
    a=_signed_uv_areas(uv,old);b=_signed_uv_areas(uv,new)
    if not np.isfinite(a).all() or not np.isfinite(b).all():return False
    # Positive and equal signed areas plus the identical oriented exterior
    # establish the same convex two-triangle domain, not a sampled hole test.
    scale=max(float(np.abs(a).sum()),float(np.abs(b).sum()),np.finfo(float).tiny)
    if np.any(a<=0) or np.any(b<=64*np.finfo(float).eps*scale):return False
    if abs(float(a.sum()-b.sum()))>128*np.finfo(float).eps*scale:return False
    def exterior(t):
        directed=Counter((int(r[k]),int(r[(k+1)%3])) for r in t for k in range(3))
        return sorted((edge,n-directed.get(edge[::-1],0)) for edge,n in directed.items() if n>directed.get(edge[::-1],0))
    return exterior(old)==exterior(new)


def _cone_parameters(surface,point):
    return ElSLib.Parameters_s(surface.Cone(),gp_Pnt(*[float(x) for x in point]))


def audit_cone_patch(face,tri,indices,location,linear,unit_scale=.001):
    """Audit native/output geometry against the CAD cone and trimmed face.

    Forward and reverse distances are deterministic samples, not a global
    Hausdorff proof. UV patch equality and unaltered boundary carry coverage.
    """
    local=TopoDS.Face_s(face.Located(TopLoc_Location()).Oriented(TopAbs_FORWARD))
    surface=BRep_Tool.Surface_s(local)
    if not isinstance(surface,Geom_ConicalSurface):return dict(accepted=False,reason='not_analytic_cone')
    nodes=local_nodes(tri);uv=np.array([tri.UVNode(i).Coord() for i in range(1,tri.NbNodes()+1)])
    q=quantized_nodes(tri,location,unit_scale)
    inv=location.Transformation().Inverted()
    qlocal=np.array([gp_Pnt(*[float(x) for x in p]).Transformed(inv).Coord() for p in q])
    max_surface=0.;max_trimmed=0.;max_reverse=0.;min_native=1.;min_output=1.;samples=0
    limit=linear*1.0001+1e-7;tol=max(1e-7,BRep_Tool.Tolerance_s(local))
    classifier=BRepClass_FaceClassifier()
    def rejected(reason,**kw):return dict(accepted=False,reason=reason,**kw)
    for stream,coords in [('native',nodes),('float32',qlocal)]:
        points=coords[indices];cross=crosses(coords,indices)
        for i,(pts,cr) in enumerate(zip(points,cross)):
            norm=float(np.linalg.norm(cr))
            if norm==0 or not math.isfinite(norm):return rejected('zero_candidate_triangle',stream=stream,triangle_index=i)
            centre=pts.mean(0);u,v=_cone_parameters(surface,centre);props=GeomLProp_SLProps(surface,u,v,1,1e-12)
            if not props.IsNormalDefined():return rejected('undefined_geometric_normal',stream=stream)
            cosine=float(np.dot(cr,props.Normal().Coord())/norm)
            if cosine<=0:return rejected('geometric_winding_opposes_cad',stream=stream,cosine=cosine)
            if stream=='native':min_native=min(min_native,cosine)
            else:min_output=min(min_output,cosine)
            for w in [(1/3,1/3,1/3),(.5,.5,0),(.5,0,.5),(0,.5,.5),(.6,.2,.2),(.2,.6,.2),(.2,.2,.6)]:
                p=np.asarray(w)@pts;pt=gp_Pnt(*[float(x) for x in p]);u,v=_cone_parameters(surface,p)
                error=pt.Distance(surface.Value(u,v));max_surface=max(max_surface,error);samples+=1
                if error>limit:return rejected('surface_distance_exceeds_budget',error_mm=error,stream=stream)
                classifier.Perform(local,gp_Pnt2d(u,v),tol)
                if classifier.State() not in (TopAbs_IN,TopAbs_ON):
                    distance=BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(pt).Vertex(),local)
                    if not distance.IsDone():return rejected('trimmed_distance_failed',stream=stream)
                    error=float(distance.Value());max_trimmed=max(max_trimmed,error)
                    if error>limit:return rejected('trimmed_face_distance_exceeds_budget',error_mm=error,stream=stream)
    mesh=nodes[indices];ed=(mesh[:,1]-mesh[:,0],mesh[:,2]-mesh[:,0]);cr=crosses(nodes,indices);cr2=np.einsum('ij,ij->i',cr,cr)
    for domain in uv[indices]:
        for ia in range(5):
            for ib in range(5-ia):
                w=np.array([ia,ib,4-ia-ib])/4;u,v=w@domain
                p=surface.Value(float(u),float(v))
                error=_distance_to_triangles(np.array(p.Coord()),mesh,ed,cr,cr2)
                max_reverse=max(max_reverse,error);samples+=1
                if error>limit:return rejected('cad_to_patch_sample_exceeds_budget',error_mm=error)
    return dict(accepted=True,sampled_surface_distance_mm=max_surface,sampled_trimmed_distance_mm=max_trimmed,sampled_cad_to_mesh_distance_mm=max_reverse,
                native_min_cross_cad_normal_cosine=min_native,float32_min_cross_cad_normal_cosine=min_output,samples=samples,
                limitations='Finite barycentric CAD/mesh samples; UV domain and boundary invariant separately checked. No global Hausdorff or whole-model validity claim.')


def _repair_cone_face(face,fi,linear,unit_scale):
    loc=TopLoc_Location();tri=BRep_Tool.Triangulation_s(face,loc)
    if tri is None or not tri.NbTriangles():return []
    triangles=triangle_indices(tri);q=quantized_nodes(tri,loc,unit_scale);bad=zero_indices(q,triangles)
    if not len(bad):return []
    local=TopoDS.Face_s(face.Located(TopLoc_Location()).Oriented(TopAbs_FORWARD));surface=BRep_Tool.Surface_s(local)
    if not isinstance(surface,Geom_ConicalSurface):return []
    if not tri.HasUVNodes():return [dict(face_index=fi,accepted=False,reason='missing_uv_for_patch_proof',triangle_indices=bad.tolist())]
    uv=np.array([tri.UVNode(i).Coord() for i in range(1,tri.NbNodes()+1)]);records=[]
    for ti in bad:
        ti=int(ti)
        if np.any(crosses(q,triangles[[ti]])!=0):continue
        attempts=[];chosen=None
        for k in range(3):
            a,b,c=map(int,np.roll(triangles[ti],-k))
            neighbors=[j for j,t in enumerate(triangles) if j!=ti and a in t and b in t]
            if len(neighbors)!=1:
                attempts.append(dict(edge=[a,b],reason='not_unique_interior_neighbor'));continue
            j=neighbors[0];other=triangles[j]
            if not any(int(other[z])==b and int(other[(z+1)%3])==a for z in range(3)):
                attempts.append(dict(edge=[a,b],reason='neighbor_orientation_conflict'));continue
            remaining=[int(x) for x in other if x not in (a,b)]
            if len(remaining)!=1 or remaining[0]==c:
                attempts.append(dict(edge=[a,b],reason='not_four_distinct_node_indices'));continue
            d=remaining[0];new=np.array([[c,a,d],[c,d,b]],dtype=np.int64);old=triangles[[ti,j]]
            if boundary_signature(old)!=boundary_signature(new) or not _same_uv_patch(uv,old,new):
                attempts.append(dict(edge=[a,b],reason='uv_patch_or_boundary_changes'));continue
            if len(zero_indices(q,new)):
                attempts.append(dict(edge=[a,b],reason='candidate_still_degenerate'));continue
            existing=[z for z,t in enumerate(triangles) if z not in (ti,j) and any(set(t)==set(n) for n in new)]
            if existing:
                attempts.append(dict(edge=[a,b],reason='duplicate_candidate_triangle'));continue
            audit=audit_cone_patch(face,tri,new,loc,linear,unit_scale)
            attempts.append(dict(edge=[a,b],neighbor_triangle=j,**audit))
            if audit['accepted']:
                chosen=(j,new,audit);break
        row=dict(face_index=fi,triangle_index=ti,method='interior_diagonal_flip',attempts=attempts,accepted=False)
        if chosen is None:
            row['reason']='no_safe_diagonal_flip';records.append(row);continue
        j,new,audit=chosen;candidate=triangles.copy();candidate[[ti,j]]=new
        before=len(zero_indices(q,triangles));after=len(zero_indices(q,candidate))
        if after>=before or boundary_signature(triangles)!=boundary_signature(candidate):
            row['reason']='whole_face_postcondition_failed';records.append(row);continue
        transaction=replace_triangle_indices([(tri,(candidate+1).tolist())],validate=lambda:np.array_equal(triangle_indices(tri),candidate))
        row.update(transaction=transaction)
        if not transaction['accepted']:
            row['reason']='transaction_rejected';records.append(row);continue
        triangles=candidate
        row.update(accepted=True,reason='same_uv_patch_and_boundary_geometric_audit_passed',neighbor_triangle=j,
                   zero_before=before,zero_after=after,triangle_count_unchanged=True,node_attributes_unchanged=True,cad_boundary_unchanged=True,**{k:v for k,v in audit.items() if k!='accepted'})
        records.append(row)
    return records


def repair_float32_degeneracy(shape,linear,unit_scale=.001):
    """Call after ordinary mesh/coverage repair; report unrepairable zeros."""
    start=time.perf_counter();faces=face_list(shape);before,initial=count_float32_zeros(faces,unit_scale)
    records=[]
    if not before:
        return dict(schema='forgebridge.float32_precision_repair.v1',zero_before=0,zero_after=0,zero_fixed=0,interior_flips=0,interior_records=[],edge_repair=None,initial=[],unresolved=[],elapsed_seconds=time.perf_counter()-start,accepted=True)
    for flagged in initial:
        fi=flagged['face_index'];face=faces[fi]
        if any(i!=fi and face.IsPartner(other) for i,other in enumerate(faces)):
            records.append(dict(face_index=fi,accepted=False,reason='shared_face_triangulation_requires_all_owners_audit'))
            continue
        records.extend(_repair_cone_face(face,fi,linear,unit_scale))
    middle=before-sum(r.get('zero_before',0)-r.get('zero_after',0) for r in records if r['accepted'])
    edge_report=None
    if middle:
        from .edge_precision import repair_short_circular_edges
        edge_report=repair_short_circular_edges(shape,linear,unit_scale)
    after,unresolved=count_float32_zeros(faces,unit_scale)
    return dict(schema='forgebridge.float32_precision_repair.v1',zero_before=before,zero_after=after,zero_fixed=before-after,
                interior_flips=sum(r['accepted'] for r in records),interior_records=records,edge_repair=edge_report,initial=initial,unresolved=unresolved,
                elapsed_seconds=time.perf_counter()-start,accepted=after==0,
                scope='Local node positions transformed to definition space then metres/float32; actual exported GLB is audited separately. No source B-rep, label, placement, or material edits.')
