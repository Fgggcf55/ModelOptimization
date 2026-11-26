"""Locally repair positive-area conical triangles inverted by float32 export.

Call after ordinary meshing and exact-zero precision repairs. Each accepted change retains all
node attributes and the complete two-triangle UV domain and mesh boundary.
"""
import math
import time
import numpy as np
from OCP.BRep import BRep_Tool
from OCP.BRepTools import BRepTools
from OCP.Geom import Geom_ConicalSurface
from OCP.GeomLProp import GeomLProp_SLProps
from OCP.TopLoc import TopLoc_Location
from OCP.TopAbs import TopAbs_FORWARD
from OCP.TopoDS import TopoDS
from OCP.gp import gp_Pnt
from forgebridge.precision import (face_list,triangle_indices,local_nodes,quantized_nodes,zero_indices,crosses,
                                 _same_uv_patch,boundary_signature,audit_cone_patch)
from forgebridge.triangulation_update import replace_triangle_indices


def cone_geometry_audit(face,tri=None,unit_scale=.001,indices=None):
    loc=TopLoc_Location();active=BRep_Tool.Triangulation_s(face,loc)
    if tri is None:tri=active
    local=TopoDS.Face_s(face.Located(TopLoc_Location()).Oriented(TopAbs_FORWARD));surface=BRep_Tool.Surface_s(local)
    if not isinstance(surface,Geom_ConicalSurface):return dict(applicable=False,reason='not_analytic_cone')
    if tri is None or not tri.HasUVNodes():return dict(applicable=False,reason='missing_mesh_or_uv')
    triangles=triangle_indices(tri) if indices is None else np.asarray(indices,dtype=np.int64)
    nodes=local_nodes(tri);qworld=quantized_nodes(tri,loc,unit_scale);inverse=loc.Transformation().Inverted()
    q=np.array([gp_Pnt(*map(float,p)).Transformed(inverse).Coord() for p in qworld]);uv=np.array([tri.UVNode(i).Coord() for i in range(1,tri.NbNodes()+1)])
    native=crosses(nodes,triangles);output=crosses(q,triangles);output_len=np.linalg.norm(output,axis=1);native_len=np.linalg.norm(native,axis=1)
    cone=surface.Cone();bounds=BRepTools.UVBounds_s(local);interior_v=(bounds[2]+bounds[3])/2
    interior_r=cone.RefRadius()+interior_v*math.sin(cone.SemiAngle());budget=64*math.ulp(max(abs(x) for x in [cone.RefRadius(),*cone.Location().Coord(),*cone.Apex().Coord()]))
    inverted=[];zero=[];unknown=[];details=[]
    for i,row in enumerate(triangles):
        if output_len[i]==0:zero.append(i);continue
        u,v=uv[row].mean(0);radial=cone.RefRadius()+v*math.sin(cone.SemiAngle())
        if abs(radial)<=budget or radial*interior_r<=0:
            unknown.append(dict(triangle_index=i,reason='centroid_at_pole_or_other_nappe'));continue
        props=GeomLProp_SLProps(surface,float(u),float(v),1,1e-12)
        if not props.IsNormalDefined():unknown.append(dict(triangle_index=i,reason='undefined_cad_normal'));continue
        normal=np.array(props.Normal().Coord());oc=float(output[i]@normal/output_len[i]);nc=float(native[i]@normal/native_len[i]) if native_len[i] else None
        if oc<0:
            inverted.append(i);details.append(dict(triangle_index=i,native_cross_cad_cosine=nc,output_cross_cad_cosine=oc,native_area_mm2=float(native_len[i]/2),output_area_mm2=float(output_len[i]/2),centroid_uv=[float(u),float(v)]))
    return dict(applicable=True,zero_indices=zero,inverted_indices=inverted,unclassified=unknown,inverted_details=details,triangles=len(triangles),criterion='Underlying forward cone surface normal at triangle UV centroid, away from coordinate-roundoff pole and on face interior nappe; quantized coordinates returned to local face frame.')


def _repair(face,fi,linear,unit_scale):
    loc=TopLoc_Location();tri=BRep_Tool.Triangulation_s(face,loc);initial=cone_geometry_audit(face,tri,unit_scale)
    if not initial['applicable'] or not initial['inverted_indices']:return []
    triangles=triangle_indices(tri);uv=np.array([tri.UVNode(i).Coord() for i in range(1,tri.NbNodes()+1)]);q=quantized_nodes(tri,loc,unit_scale);records=[]
    for ti in initial['inverted_indices']:
        before=cone_geometry_audit(face,tri,unit_scale,triangles)
        if ti not in before['inverted_indices']:continue
        attempts=[];chosen=None
        for k in range(3):
            a,b,c=map(int,np.roll(triangles[ti],-k));neighbors=[j for j,t in enumerate(triangles) if j!=ti and a in t and b in t]
            if len(neighbors)!=1:attempts.append(dict(edge=[a,b],reason='not_unique_interior_neighbor'));continue
            j=neighbors[0];other=triangles[j]
            if not any(int(other[z])==b and int(other[(z+1)%3])==a for z in range(3)):
                attempts.append(dict(edge=[a,b],reason='neighbor_orientation_conflict'));continue
            remaining=[int(x) for x in other if x not in (a,b)]
            if len(remaining)!=1 or remaining[0]==c:
                attempts.append(dict(edge=[a,b],reason='not_four_distinct_nodes'));continue
            d=remaining[0];new=np.array([[c,a,d],[c,d,b]],dtype=np.int64);old=triangles[[ti,j]]
            if not _same_uv_patch(uv,old,new) or boundary_signature(old)!=boundary_signature(new):
                attempts.append(dict(edge=[a,b],reason='uv_domain_or_boundary_changes'));continue
            if len(zero_indices(q,new)):
                attempts.append(dict(edge=[a,b],reason='candidate_has_zero_area'));continue
            if any(z not in (ti,j) and any(set(t)==set(n) for n in new) for z,t in enumerate(triangles)):
                attempts.append(dict(edge=[a,b],reason='duplicate_triangle'));continue
            patch=audit_cone_patch(face,tri,new,loc,linear,unit_scale)
            if not patch['accepted']:
                attempts.append(dict(edge=[a,b],neighbor_triangle=j,**patch));continue
            candidate=triangles.copy();candidate[[ti,j]]=new;after=cone_geometry_audit(face,tri,unit_scale,candidate)
            if (len(after['inverted_indices'])>=len(before['inverted_indices']) or
                not set(after['inverted_indices']).issubset(before['inverted_indices']) or
                not set(after['zero_indices']).issubset(before['zero_indices']) or
                after['unclassified']!=before['unclassified'] or
                boundary_signature(candidate)!=boundary_signature(triangles)):
                attempts.append(dict(edge=[a,b],reason='whole_face_no_new_defect_guard_rejected'));continue
            attempts.append(dict(edge=[a,b],neighbor_triangle=j,accepted=True,patch=patch));chosen=(j,candidate,after,patch);break
        record=dict(face_index=fi,triangle_index=ti,method='positive_area_inversion_diagonal_flip',before_geometry=before,attempts=attempts,accepted=False)
        if chosen is None:
            record['reason']='no_safe_local_flip';records.append(record);continue
        j,candidate,after,patch=chosen
        result=replace_triangle_indices([(tri,(candidate+1).tolist())],validate=lambda:np.array_equal(triangle_indices(tri),candidate))
        record.update(transaction=result)
        if result['accepted']:
            triangles=candidate;record.update(accepted=True,reason='same_uv_patch_and_boundary_no_new_output_inversions_or_zeros',neighbor_triangle=j,after_geometry=after,patch_audit=patch,node_attributes_unchanged=True,triangle_count_unchanged=True)
        else:record['reason']='transaction_rejected'
        records.append(record)
    return records


def repair_quantized_cone_inversions(shape,linear,unit_scale=.001):
    started=time.perf_counter();faces=face_list(shape);records=[];before=[];after=[];unassessed=[]
    for fi,face in enumerate(faces):
        audit=cone_geometry_audit(face,unit_scale=unit_scale)
        if not audit['applicable']:
            if audit['reason']!='not_analytic_cone':unassessed.append(dict(face_index=fi,reason=audit['reason']))
            continue
        before.append(dict(face_index=fi,**audit))
        if audit['inverted_indices']:
            if any(i!=fi and face.IsPartner(f) for i,f in enumerate(faces)):
                records.append(dict(face_index=fi,accepted=False,reason='shared_face_triangulation_requires_all_owners_audit'))
            else:records.extend(_repair(face,fi,linear,unit_scale))
        after.append(dict(face_index=fi,**cone_geometry_audit(face,unit_scale=unit_scale)))
    return dict(schema='forgebridge.cone_inversions.v1',accepted=not unassessed and all(not r['inverted_indices'] and not r['zero_indices'] and not r['unclassified'] for r in after),scan_complete=not unassessed and all(not r['unclassified'] for r in after),unassessed_faces=unassessed,inverted_before=sum(len(r['inverted_indices']) for r in before),inverted_after=sum(len(r['inverted_indices']) for r in after),zero_before=sum(len(r['zero_indices']) for r in before),zero_after=sum(len(r['zero_indices']) for r in after),accepted_flips=sum(r['accepted'] for r in records),records=records,before_cones=before,after_cones=after,elapsed_seconds=time.perf_counter()-started,limitations=['Local conical patch repair only; unassessed faces and ambiguous domains are reported.','Preserved UV domain and mesh boundary; finite CAD samples are not a whole-model distance certificate.','Other surface types and near-pole unclassified triangle domains are not certified.'])
