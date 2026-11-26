"""Conservative wrong-nappe normal correction at numeric cone poles.

No geometry, topology, UV, CAD tolerance, or existing valid normal is modified.
When a normal array is missing, the OCCT 7.8.1 writer path is reproduced and a
float32 output guard rejects any change at a non-target node. Transactions keep
the original triangulation handles and support explicit, exact rollback.

Writer behavior references (implementation studied, not copied):
https://github.com/Open-Cascade-SAS/OCCT/blob/V7_8_1/src/RWMesh/RWMesh_FaceIterator.cxx
https://github.com/Open-Cascade-SAS/OCCT/blob/V7_8_1/src/RWMesh/RWMesh_FaceIterator.hxx
https://github.com/Open-Cascade-SAS/OCCT/blob/V7_8_1/src/RWGltf/RWGltf_CafWriter.cxx
"""
from __future__ import annotations
import math
import numpy as np
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepLProp import BRepLProp_SLProps
from OCP.BRepTools import BRepTools
from OCP.GeomAbs import GeomAbs_Cone
from OCP.TopAbs import TopAbs_FACE, TopAbs_FORWARD, TopAbs_REVERSED
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS
from OCP.gp import gp_Dir, gp_Vec3f


def faces_of(shape):
    it=TopExp_Explorer(shape,TopAbs_FACE);result=[]
    while it.More():result.append(TopoDS.Face_s(it.Current()));it.Next()
    return result


def raw_normals(tri):
    if not tri.HasNormals():return None
    rows=[]
    for i in range(1,tri.NbNodes()+1):
        v=gp_Vec3f();tri.Normal(i,v);rows.append((v.x(),v.y(),v.z()))
    return np.asarray(rows,dtype=np.float32)


def local_writer_normals(face,tri):
    """Reproduce writer normals before placement/orientation; reject fallback DZ."""
    local=TopoDS.Face_s(face.Located(TopLoc_Location()).Oriented(TopAbs_FORWARD))
    adaptor=BRepAdaptor_Surface(local,False)
    rows=[]
    if tri.HasNormals():
        raw=raw_normals(tri)
        for v in raw:
            if not np.isfinite(v).all() or not float(np.linalg.norm(v)):
                raise ValueError('undefined_existing_normal')
            rows.append(gp_Dir(*[float(x) for x in v]).Coord())
    else:
        if not tri.HasUVNodes():raise ValueError('missing_uv_for_writer_normal')
        props=BRepLProp_SLProps(adaptor,1,1e-12)
        for i in range(1,tri.NbNodes()+1):
            uv=tri.UVNode(i);props.SetParameters(uv.X(),uv.Y())
            if not props.IsNormalDefined():raise ValueError('undefined_surface_normal_writer_fallback_rejected')
            rows.append(props.Normal().Coord())
    return np.asarray(rows,dtype=float)


def predicted_writer_normals(face,tri,location):
    rows=local_writer_normals(face,tri);result=[]
    for row in rows:
        direction=gp_Dir(*[float(x) for x in row])
        direction.Transform(location.Transformation())
        if face.Orientation()==TopAbs_REVERSED:direction.Reverse()
        result.append(direction.Coord())
    # The diagnostic exporter keeps source axes in primitive data and changes
    # only the root transform to glTF Y-up; no further normal-array rotation.
    return np.asarray(result,dtype=np.float32)


def _snapshot_geometry(tri):
    return (tuple(tri.Node(i).Coord() for i in range(1,tri.NbNodes()+1)),
            tuple(tri.Triangle(i).Get() for i in range(1,tri.NbTriangles()+1)),
            tuple(tri.UVNode(i).Coord() for i in range(1,tri.NbNodes()+1)) if tri.HasUVNodes() else None)


def _restore(tri,original):
    if original is None:
        tri.RemoveNormals()
    else:
        if not tri.HasNormals():tri.AddNormals()
        for i,row in enumerate(original,1):tri.SetNormal(i,gp_Vec3f(*[float(x) for x in row]))


def _set_raw(tri,rows):
    if not tri.HasNormals():tri.AddNormals()
    for i,row in enumerate(rows,1):tri.SetNormal(i,gp_Vec3f(*[float(x) for x in row]))


def _face_candidate(face,fi):
    loc=TopLoc_Location();tri=BRep_Tool.Triangulation_s(face,loc)
    if tri is None or not tri.NbTriangles():return None,None
    local=TopoDS.Face_s(face.Located(TopLoc_Location()).Oriented(TopAbs_FORWARD))
    adaptor=BRepAdaptor_Surface(local,False)
    if adaptor.GetType()!=GeomAbs_Cone:return None,None
    report=dict(face_index=fi,accepted=False,applied=False,wrong_poles=[],numeric_poles=[],rejections=[])
    if not tri.HasUVNodes():report['reason']='cone_missing_uv';return report,None
    cone=adaptor.Cone();sine=math.sin(cone.SemiAngle());cosine=math.cos(cone.SemiAngle())
    if abs(sine)<1e-12 or abs(cosine)<1e-12:
        report['reason']='ill_conditioned_cone_angle';return report,None
    xyz=np.asarray([tri.Node(i).Coord() for i in range(1,tri.NbNodes()+1)])
    uv=np.asarray([tri.UVNode(i).Coord() for i in range(1,tri.NbNodes()+1)])
    indices=np.asarray([tri.Triangle(i).Get() for i in range(1,tri.NbTriangles()+1)],int)-1
    apex=np.asarray(cone.Apex().Coord());origin=np.asarray(cone.Location().Coord());axis=np.asarray(cone.Axis().Direction().Coord())
    maxcoord=max(abs(x) for x in [*xyz.ravel(),*apex,*origin,cone.RefRadius(),cone.RefRadius()/sine])
    budget=64*math.ulp(maxcoord)
    radial=cone.RefRadius()+uv[:,1]*sine;distance=np.linalg.norm(xyz-apex,axis=1)
    candidates=np.flatnonzero((distance<=budget)&(np.abs(radial)<=budget))
    if not len(candidates):return None,None
    report.update(node_count=tri.NbNodes(),triangle_count=tri.NbTriangles(),original_has_normals=tri.HasNormals(),
                  coordinate_roundoff_budget_mm=budget,source_face_tolerance_mm=BRep_Tool.Tolerance_s(local),
                  tolerance_used_for_selection=False,orientation=str(face.Orientation()),
                  location_determinant=float(loc.Transformation().VectorialPart().Determinant()))
    bounds=BRepTools.UVBounds_s(local);ends=np.asarray([cone.RefRadius()+v*sine for v in bounds[2:]])
    interior=float(ends.mean())
    if abs(interior)<=budget or (ends.min() < -budget and ends.max() > budget):
        report['reason']='face_interior_nappe_ambiguous';return report,None
    nappe=1 if interior>0 else -1
    try:baseline_local=local_writer_normals(face,tri)
    except Exception as exc:report['reason']=str(exc);return report,None
    baseline_export=predicted_writer_normals(face,tri,loc)
    expected_axial=-sine*nappe
    changes={}
    for i in candidates:
        i=int(i);inc=np.flatnonzero(np.any(indices==i,axis=1))
        row=dict(node_index=i,xyz_apex_distance_mm=float(distance[i]),uv_radius_mm=float(radial[i]),
                 budget_mm=budget,incident_triangles=inc.tolist(),interior_nappe=nappe,
                 old_normal=baseline_local[i].tolist(),accepted=False)
        if not len(inc):row['reason']='unreferenced_numeric_pole';report['numeric_poles'].append(row);continue
        centers=xyz[indices[inc]].mean(1)
        center_v=((centers-origin)@axis)/cosine
        center_radial=cone.RefRadius()+center_v*sine
        row['incident_centroid_signed_radii_mm']=center_radial.tolist()
        if np.any(nappe*center_radial<=budget):
            row['reason']='incident_centroid_nappe_ambiguous_or_conflicting';report['numeric_poles'].append(row);report['rejections'].append(row);continue
        old_axis=float(baseline_local[i]@axis)
        row.update(old_normal_axis_dot=old_axis,expected_normal_axis_sign=expected_axial)
        if old_axis*expected_axial>0:
            row['reason']='existing_pole_nappe_correct_preserved';report['numeric_poles'].append(row);continue
        if abs(old_axis)<1e-12:
            row['reason']='existing_pole_normal_axis_ambiguous';report['numeric_poles'].append(row);report['rejections'].append(row);continue
        ax3=cone.Position()
        radial_dir=math.cos(uv[i,0])*np.asarray(ax3.XDirection().Coord())+math.sin(uv[i,0])*np.asarray(ax3.YDirection().Coord())
        limit=nappe*(cosine*radial_dir-sine*axis)
        new=-baseline_local[i]
        # Only a true opposite-nappe normal at the existing UV direction is
        # corrected. Sector-average or arbitrary suspicious normals are left
        # for a separate geometric audit, not silently replaced.
        dot=float(new@limit)
        if dot<1-1e-10:
            row.update(reason='wrong_axis_but_not_opposite_uv_limit',flipped_dot_uv_limit=dot)
            report['numeric_poles'].append(row);report['rejections'].append(row);continue
        row.update(accepted=True,reason='opposite_nappe_normal_at_numeric_pole',new_normal=new.tolist(),flipped_dot_uv_limit=dot)
        changes[i]=new;report['wrong_poles'].append(i);report['numeric_poles'].append(row)
    if not changes:
        report.update(accepted=not report['rejections'],reason='no_proven_wrong_nappe_normal',target_count=0)
        return report,None
    original=raw_normals(tri)
    candidate=tri.Copy()
    if original is None:
        _set_raw(candidate,baseline_local.astype(np.float32))
    for i,row in changes.items():candidate.SetNormal(i+1,gp_Dir(*[float(x) for x in row]))
    proposed_export=predicted_writer_normals(face,candidate,loc)
    target=np.zeros(tri.NbNodes(),bool);target[list(changes)]=True
    unexpected=np.flatnonzero(np.any(baseline_export!=proposed_export,axis=1)&~target)
    report.update(target_count=len(changes),non_target_output_bit_changes=unexpected.tolist(),
                  output_bitwise_guard_passed=not len(unexpected))
    if len(unexpected):
        report['reason']='normal_array_float_roundtrip_changes_non_target_output';return report,None
    report.update(accepted=True,reason='only_proven_wrong_nappe_output_normals_change')
    return report,dict(face=face,face_index=fi,tri=tri,loc=loc,original=original,
                       raw_candidate=raw_normals(candidate),geometry=_snapshot_geometry(tri),
                       baseline_export=baseline_export,expected_export=proposed_export,
                       target_indices=sorted(changes))


class NormalCorrectionPlan:
    """Preflight-only plan; apply/rollback update normal arrays, never geometry."""
    def __init__(self,shape):
        self._staged=[];self._applied=False;self._mutated=[];rows=[];faces=faces_of(shape)
        for fi,face in enumerate(faces):
            row,stage=_face_candidate(face,fi)
            if row is None:continue
            if stage is not None:
                tri=stage['tri']
                shared=[]
                for oi,other in enumerate(faces):
                    if oi!=fi and BRep_Tool.Triangulation_s(other,TopLoc_Location()) is tri:shared.append(oi)
                if shared:row.update(accepted=False,reason='shared_handle_requires_all_owners_guard',other_owners=shared);stage=None
            rows.append(row)
            if stage is not None:self._staged.append(stage)
        self.report=dict(schema='forgebridge.numeric_pole_normals.v1',faces=rows,
                         accepted=all(r['accepted'] for r in rows if r.get('target_count',0)),applied=False,
                         scan_complete=all(r['accepted'] and not r['rejections'] for r in rows),
                         unassessed_face_indices=[r['face_index'] for r in rows if not r['accepted'] and not r.get('target_count',0)],
                         targeted_nodes=sum(len(s['target_indices']) for s in self._staged),
                         targeted_faces=len(self._staged),
                         scope='Normal-array-only correction; identical CAD, mesh topology, UVs, positions and non-target exported float32 normals required. Actual RWGltf export must be checked separately.')

    def apply(self,validate=None):
        if self._applied:raise RuntimeError('normal_correction_already_applied')
        try:
            for s in self._staged:
                if _snapshot_geometry(s['tri'])!=s['geometry']:
                    raise RuntimeError('geometry_changed_since_normal_plan')
                now=raw_normals(s['tri'])
                if (now is None)!=(s['original'] is None) or (now is not None and not np.array_equal(now,s['original'])):
                    raise RuntimeError('normals_changed_since_normal_plan')
            for s in self._staged:
                self._mutated.append(s)
                _set_raw(s['tri'],s['raw_candidate'])
            self._applied=bool(self._staged)
            for s in self._staged:
                if _snapshot_geometry(s['tri'])!=s['geometry'] or not np.array_equal(predicted_writer_normals(s['face'],s['tri'],s['loc']),s['expected_export']):
                    raise RuntimeError('normal_update_postcondition_failed')
            if validate is not None:
                checked=validate()
                if checked is False or (isinstance(checked,dict) and checked.get('accepted') is False):
                    raise RuntimeError('external_validation_rejected')
            self.report['applied']=bool(self._staged)
            self.report['transaction_accepted']=True
            for row in self.report['faces']:
                if row['face_index'] in {s['face_index'] for s in self._staged}:row['applied']=True
            return self.report
        except Exception as exc:
            self.rollback()
            self.report.update(applied=False,transaction_accepted=False,transaction_rejected=str(exc))
            return self.report

    def rollback(self):
        for s in self._mutated:_restore(s['tri'],s['original'])
        for s in self._mutated:
            now=raw_normals(s['tri'])
            if (now is None)!=(s['original'] is None) or (now is not None and not np.array_equal(now,s['original'])):
                raise RuntimeError('normal_rollback_failed_stop_export')
        self._mutated=[];self._applied=False;self.report['applied']=False
        for row in self.report['faces']:row['applied']=False
        return self.report


def plan_normal_corrections(shape):
    return NormalCorrectionPlan(shape)


def correct_wrong_nappe_pole_normals(shape):
    """Apply guarded corrections and return JSON-safe accepted/rejected evidence.

    A rejected face is unchanged. Missing UV or ambiguous poles are reported as
    unassessed. A failed rollback raises and the caller must stop export. Use
    plan_normal_corrections instead when external validation needs rollback.
    """
    return plan_normal_corrections(shape).apply()
