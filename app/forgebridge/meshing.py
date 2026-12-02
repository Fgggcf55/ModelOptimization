"""Mesh each referenced part once, with bounded retries and complete face audit."""
import math
from pathlib import Path

def mesh_document(tool, roots, linear, angle, emit, diagnostics=None, cad_candidates=None):
    from OCP.TDF import TDF_Label,TDF_LabelSequence,TDF_Tool
    from OCP.TCollection import TCollection_AsciiString,TCollection_ExtendedString
    from OCP.TDataStd import TDataStd_Name
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.BRepTools import BRepTools
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopoDS import TopoDS
    from OCP.BRep import BRep_Tool,BRep_Builder
    from OCP.TopLoc import TopLoc_Location
    from OCP.IMeshTools import IMeshTools_Parameters,IMeshTools_MeshAlgoType_Delabella
    def entry(label):
        value=TCollection_AsciiString();TDF_Tool.Entry_s(label,value);return value.ToCString()
    def name(label):
        a=TDataStd_Name()
        return a.Get().ToExtString() if label.FindAttribute(TDataStd_Name.GetID_s(),a) else entry(label)
    definitions={};active=set();visited=set()
    def collect(label):
        ref=TDF_Label()
        if tool.GetReferredShape_s(label,ref):
            from .cad_source import generated_occurrence
            pname,rname=name(label),name(ref)
            if rname and (pname.isdecimal() or generated_occurrence(pname)):
                TDataStd_Name.Set_s(label,TCollection_ExtendedString(rname,True))
            label=ref
        key=entry(label)
        if key in active:raise ValueError('装配引用存在循环：'+key)
        if key in visited:return
        active.add(key)
        children=TDF_LabelSequence()
        if tool.GetComponents_s(label,children):
            for j in range(1,children.Length()+1):collect(children.Value(j))
        else:definitions[key]=(label,tool.GetShape_s(label))
        active.remove(key);visited.add(key)
    for k in range(1,roots.Length()+1):collect(roots.Value(k))
    failed=[];repairs=[];conformity=[];coverage_audits=[];zero_area_cleanup=[];precision_repairs=[];geometric_repairs=[];pole_normal_repairs=[];scanned_cones=0;total_faces=0
    def face_list(shape):
        out=[];it=TopExp_Explorer(shape,TopAbs_FACE)
        while it.More():out.append(TopoDS.Face_s(it.Current()));it.Next()
        return out
    def missing(faces):
        result=[]
        for index,f in enumerate(faces):
            t=BRep_Tool.Triangulation_s(f,TopLoc_Location())
            if t is None or t.NbTriangles()==0:result.append((index,f))
        return result
    for number,(key,(label,shape)) in enumerate(definitions.items(),1):
        faces=face_list(shape);total_faces+=len(faces)
        emit('progress',percent=20+int(50*(number-1)/max(1,len(definitions))),message=f'网格化部件 {number}/{len(definitions)} · {name(label)}')
        BRepMesh_IncrementalMesh(shape,linear,False,math.radians(angle),False)
        # OCCT can also emit zero-area pole triangles on otherwise meshed
        # faces. Removing only exact zero area preserves all finite-area facets.
        from .repair import _remove_zero_area_triangles
        for index,face in enumerate(faces):
            tri_location=TopLoc_Location()
            tri=BRep_Tool.Triangulation_s(face,tri_location)
            cleaned,removed=_remove_zero_area_triangles(tri)
            if removed:
                from .triangulation_update import replace_triangulations
                transaction=replace_triangulations([(face,tri,cleaned,tri_location)])
                if not transaction['accepted']:
                    raise RuntimeError('原生零面积面清理无法保留曲面/边数据：'+name(label)+' · '+str(transaction))
                zero_area_cleanup.append({'part':name(label),'label':key,'face_index':index,'removed_triangles':removed,'transaction':transaction})
        bad=missing(faces)
        if bad:
            original=len(bad)
            from .repair import recover_face
            recovered=[];errors=[]
            methods={};attempts={}
            for index,face in bad:
                try:
                    detail={};attempts[index]=detail
                    result=recover_face(face,linear,angle,diagnostics=detail)
                    if result:recovered.append(index);methods[str(index)]=result
                except Exception as exc:errors.append({'face_index':index,'reason':str(exc)})
            if recovered:repairs.append({'part':name(label),'label':key,'recovered_faces':len(recovered),'face_indices':recovered,'methods':methods,'max_deflection_mm':linear})
            bad=missing(faces)
            if recovered and not bad:
                from .conformity import conform_repaired_edges
                edge_result=conform_repaired_edges(faces,recovered,linear)
                edge_result.update(part=name(label),label=key,repaired_face_indices=recovered)
                conformity.append(edge_result)
                if edge_result.get('accepted'):
                    from .coverage import audit_repaired_solid_coverage
                    coverage_result=audit_repaired_solid_coverage(shape,faces,recovered,linear,angle)
                    coverage_result.update(part=name(label),label=key)
                    coverage_audits.append(coverage_result)
                if not edge_result.get('accepted'):
                    emit('progress',percent=20+int(50*number/max(1,len(definitions))),message='共享边修复待检查 · '+name(label))
        if not bad:
            from .precision import repair_float32_degeneracy
            precision=repair_float32_degeneracy(shape,linear,unit_scale=.001)
            if precision['zero_before'] or precision['zero_after']:
                precision.update(part=name(label),label=key)
                precision_repairs.append(precision)
            from .geometric_precision import repair_quantized_cone_inversions
            geometric=repair_quantized_cone_inversions(shape,linear,unit_scale=.001)
            scanned_cones+=len(geometric['before_cones'])
            if geometric['inverted_before'] or geometric['inverted_after'] or not geometric['scan_complete']:
                geometric.update(part=name(label),label=key)
                geometric_repairs.append(geometric)
            from .normal_correction import correct_wrong_nappe_pole_normals
            normal_result=correct_wrong_nappe_pole_normals(shape)
            if normal_result['faces']:
                normal_result.update(part=name(label),label=key)
                pole_normal_repairs.append(normal_result)
        if cad_candidates is not None and not bad:
            from .cad_cells import capture
            capture(shape,faces,cad_candidates)
        for index,face in bad:
            record={'part':name(label),'label':key,'face_index':index,'repair_diagnostics':attempts.get(index,{})}
            if diagnostics:
                folder=Path(diagnostics);folder.mkdir(parents=True,exist_ok=True)
                p=folder/f'face-{key.replace(":","_")}-{index}.brep';BRepTools.Write_s(face,str(p));record['brep']=str(p)
            failed.append(record)
    result={'unique_parts':len(definitions),'unique_cad_faces':total_faces,'missing_faces':len(failed),'failed_faces':failed,'repairs':repairs,'zero_area_cleanup':zero_area_cleanup,'removed_zero_area_triangles':sum(x['removed_triangles'] for x in zero_area_cleanup)+sum(m.get('removed_zero_area_triangles',0) for r in repairs for m in r['methods'].values()),'partial_face_coverage_audits':coverage_audits,'partial_coverage_audit_incomplete_solids':sum(not s.get('accepted') for x in coverage_audits for s in x['solids']),'recovered_partial_faces':sum(len(x['recovered_face_indices']) for x in coverage_audits),'unresolved_witnessed_partial_faces':sum(len(s.get('witnessed_incomplete_face_indices',[])) for x in coverage_audits for s in x['solids'] if not s.get('accepted')),'cone_geometry_repairs':geometric_repairs,'cone_faces_scanned':scanned_cones,'cone_inversions_before':sum(x['inverted_before'] for x in geometric_repairs),'cone_inversions_after':sum(x['inverted_after'] for x in geometric_repairs),'cone_geometry_flips':sum(x['accepted_flips'] for x in geometric_repairs),'cone_geometry_incomplete_parts':sum(not x['scan_complete'] for x in geometric_repairs),'pole_normal_repairs':pole_normal_repairs,'pole_normal_nodes_corrected':sum(x['targeted_nodes'] for x in pole_normal_repairs if x['applied']),'pole_normal_incomplete_parts':sum(not x['scan_complete'] for x in pole_normal_repairs),'float32_precision':precision_repairs,'float32_precision_zero_before':sum(x['zero_before'] for x in precision_repairs),'float32_precision_zero_after':sum(x['zero_after'] for x in precision_repairs),'float32_precision_fixed':sum(x['zero_fixed'] for x in precision_repairs),'edge_conformity':conformity,'edge_conformity_unresolved_parts':sum(not x.get('accepted',False) for x in conformity)}
    if diagnostics:
        import json
        Path(diagnostics).mkdir(parents=True,exist_ok=True)
        (Path(diagnostics)/'mesh-audit.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    return result
