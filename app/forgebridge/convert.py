"""One conversion per process: native CAD failures cannot block the desktop UI."""
import argparse
import json
import math
import os
import sys
import tempfile
import time
from pathlib import Path
from .topology import MODES

def emit(kind,**values):
    print('FORGEBRIDGE:'+json.dumps({'event':kind,**values},ensure_ascii=False),flush=True)

def convert(source, destination, linear=.1, angle=12., overwrite=False, work=None, up='z', diagnostics=None, fbx_blender_compatible=False, polygon_mode='triangles', retain_ratio=1., *, notify_done=True, cad_surfaces=None, surface_angle=0., small_feature_mm=0., small_feature_angle=35., prepared=None):
    source=Path(source).resolve(); destination=Path(destination).resolve()
    from .simplification import validate_ratio
    retain_ratio=validate_ratio(retain_ratio)
    from .surface_settings import surface_settings
    policy=surface_settings(dict(angle_deg=surface_angle,small_mm=small_feature_mm,rough_deg=small_feature_angle))
    if (prepared is None and not source.is_file()) or source.suffix.lower() not in ('.step','.stp'):
        raise ValueError('请选择存在的 STEP 或 STP 文件。')
    if destination.suffix.lower() not in ('.glb','.fbx'): raise ValueError('输出格式必须是 GLB 或 FBX。')
    if polygon_mode not in MODES:
        raise ValueError('未知面类型：'+str(polygon_mode))
    if destination.suffix.lower()=='.glb' and polygon_mode!='triangles':
        raise ValueError('GLB 的表面使用三角形。导出原生四边面或多边面请选择 FBX。')
    if fbx_blender_compatible and destination.suffix.lower()!='.fbx': raise ValueError('Blender 兼容选项仅适用于 FBX 输出。')
    if not math.isfinite(linear) or linear<=0: raise ValueError('线性偏差必须大于 0 毫米。')
    if not math.isfinite(angle) or not 0<angle<180: raise ValueError('角度必须在 0 到 180 度之间。')
    if destination.exists() and not overwrite: raise FileExistsError('输出文件已存在，请换一个名称。')
    destination.parent.mkdir(parents=True,exist_ok=True)
    # Work inside the destination filesystem; os.replace is atomic for each output.
    with tempfile.TemporaryDirectory(prefix='.forgebridge-',dir=destination.parent) as tmp:
        if notify_done:
            emit('workspace',path=str(Path(tmp).resolve()))
        started=time.perf_counter()
        glb=Path(tmp)/'scene.glb'
        if prepared is None:
            from .step_scene import prepare_scene
            # A wiring mode defines edge flow, so the CAD surfaces are needed at
            # any retention, not only while reducing.
            if cad_surfaces is None and (retain_ratio < 1. or polygon_mode != 'triangles'):
                cad_surfaces = {}
            info = prepare_scene(source, glb, linear, angle, up, diagnostics, cad_surfaces, emit)
        else:
            import shutil
            cached, info = prepared
            shutil.copyfile(cached, glb)
            up = info['up']
        audit = info['audit']
        faces, missing = audit['unique_cad_faces'], audit['missing_faces']
        read_seconds, mesh_seconds = info['read_seconds'], info['mesh_seconds']
        t=time.perf_counter()
        # simplify_glb atomically replaces the file. A local hard link keeps
        # the original bytes available without allocating a second CAD scene.
        baseline = None
        if work and retain_ratio < 1.:
            import shutil
            baseline = Path(tmp)/'baseline.glb'
            try:
                os.link(glb, baseline)
            except OSError:
                shutil.copyfile(glb, baseline)
        from .simplification import simplify_glb
        from .glb import Scene
        simplification=simplify_glb(glb,retain_ratio,emit,cad_surfaces=cad_surfaces,default_policy=policy,
                                    cad_wiring=True if polygon_mode!='triangles' else None)
        scene=Scene(glb)
        try:
            from .output_quality import audit as audit_output, require_valid_structure
            mesh_quality=audit_output(scene)
            require_valid_structure(mesh_quality)
            mesh_quality['audited_mesh_role']='final_glb' if destination.suffix.lower()=='.glb' else 'mesh_input_to_fbx_writer'
            mesh_quality['source']=str(destination) if destination.suffix.lower()=='.glb' else None
            mesh_quality['audited_before_atomic_publish']=True
            summary=scene.summary()
            emit('progress',percent=88,message='校验网格与导出文件')
            fbx_export=None
            if destination.suffix.lower()=='.fbx':
                from .fbx import export
                result=Path(tmp)/'scene.fbx';fbx_export=export(scene,result,blender_compatible=fbx_blender_compatible,polygon_mode=polygon_mode)
            else: result=glb
            summary.update({'source':str(source),'output':str(destination),'source_up':up,'linear_mm':linear,'angle_degrees':angle,
                            'simplification':simplification,
                            'read_seconds':read_seconds,'mesh_seconds':mesh_seconds,'export_seconds':time.perf_counter()-t,
                            'elapsed_seconds':time.perf_counter()-started,'source_bytes':info['source_bytes'],
                            'output_bytes':result.stat().st_size,'cad_faces':faces,'missing_faces':missing,'mesh_audit':audit,'mesh_quality':mesh_quality})
            # Keep the complete source mesh for display. Polygon FBX previews
            # derive the selected topology from it; this is not FBX readback.
            # Never cluster, drop triangles or replace components with boxes.
            preview=str(destination) if destination.suffix.lower()=='.glb' else None
            if work and destination.suffix.lower()=='.fbx':
                import shutil
                emit('progress',percent=94,message='保留完整 GLB 网格供预览')
                preview_path=Path(work)/'preview.glb'
                preview_path.parent.mkdir(parents=True,exist_ok=True)
                staged=preview_path.with_suffix('.glb.tmp')
                shutil.copyfile(glb,staged)
                os.replace(staged,preview_path)
                preview=str(preview_path.resolve())
                mesh_quality['source']=preview
            if fbx_export is not None:
                summary['fbx_export']=fbx_export
                summary['preview_geometry']='full_glb_input_mesh' if polygon_mode=='triangles' else 'export_topology_derived_from_full_glb'
                summary['fbx_consumer_roundtrip']='not_performed'
            else:summary['preview_geometry']='full_export_mesh'
            if fbx_export is not None:
                counts=fbx_export.get('polygon_counts',{})
                method={'triangles':'source_triangles','quads_triangles':'conservative_coplanar_pairing','ngons':'bounded_planar_regions_with_trimmed_outlines','quads':'conforming_shape_preserving_subdivision'}[polygon_mode]
            else:
                unique_meshes={scene.nodes[i]['mesh'] for i,_,_ in scene.walk() if 'mesh' in scene.nodes[i]}
                unique_triangles=0
                for mi in unique_meshes:
                    for primitive in scene.data['meshes'][mi]['primitives']:
                        if primitive.get('mode',4)!=4:raise ValueError('GLB 网格包含非三角形图元。')
                        accessor=primitive.get('indices',primitive['attributes']['POSITION'])
                        unique_triangles+=int(scene.data['accessors'][accessor]['count'])//3
                counts={'source_triangles':unique_triangles,'triangles':unique_triangles,'quads':0,
                        'polygons':unique_triangles,'polygon_vertices':unique_triangles*3}
                method='source_triangles'
            engine_triangles = counts['polygon_vertices'] - 2*counts['polygons']
            export_vertices = (fbx_export['control_points'] if fbx_export is not None
                               else simplification['output_vertices'])
            histogram = (fbx_export['side_histogram'] if fbx_export is not None else {'3': unique_triangles})
            summary['mesh_output']={
                'engine_triangles':engine_triangles, 'export_vertices':export_vertices,
                'side_histogram': dict(histogram),
                'max_polygon_sides': max((int(k) for k, n in histogram.items() if n), default=0),
                'vertex_scope':'FBX control points' if fbx_export is not None else 'GLB POSITION entries',
                'requested_mode':polygon_mode,'stored_mode':polygon_mode,
                'triangles':counts.get('triangles',0),'quads':counts.get('quads',0),'ngons':counts.get('ngons',0),
                'polygons':counts.get('polygons',0),'polygon_vertices':counts.get('polygon_vertices',0),
                'source_triangles':counts.get('source_triangles',0),'counts_scope':'unique_geometry',
                'method':('cad_iso_cells_with_planar_trims' if polygon_mode in ('quads_triangles','ngons') and simplification['method']=='cad_iso_cells_with_triangle_fallback' else method),
                'density_control':simplification['method'],
                'retain_ratio':retain_ratio,'actual_triangle_retention':simplification['actual_ratio'],
                'linear_mm':linear,'angle_degrees':angle,
                'preview_mode':polygon_mode,'preview_is_fbx_readback':False,
                'quad_note':('Pure quads are a conforming subdivision of the tessellated surface, not regular artist retopology; polygon count increases.' if polygon_mode=='quads' else None)}
            summary['geometry_validation']={
                'scope':'pre_simplification_cad_tessellation',
                'post_simplification_validation':'mesh_quality plus per-component topology/boundary/bounds guards; not a whole-CAD distance proof',
                'triangulation_presence':'passed',
                'empty_face_triangulations':missing,
                'repaired_edge_conformity_unresolved_parts':audit.get('edge_conformity_unresolved_parts',0),
                'recovered_partial_planar_faces':audit.get('recovered_partial_faces',0),
                'partial_coverage_audit_incomplete_solids':audit.get('partial_coverage_audit_incomplete_solids',0),
                'classified_cone_inversions_remaining':audit.get('cone_inversions_after',0),
                'cone_geometry_incomplete_parts':audit.get('cone_geometry_incomplete_parts',0),
                'pole_normal_incomplete_parts':audit.get('pole_normal_incomplete_parts',0),
                'complete_trimmed_surface_coverage':'not_proven',
                'note':'A non-empty mesh on every CAD face does not prove full trimmed-domain coverage or a global distance bound.'}
            scene.close()
            summary['elapsed_seconds']=time.perf_counter()-started
            if destination.exists() and not overwrite: raise FileExistsError('输出路径已被占用。')
            baseline_preview = None
            if baseline is not None:
                import uuid
                folder = Path(work).resolve()
                folder.mkdir(parents=True, exist_ok=True)
                baseline_preview = folder/('reference-' + uuid.uuid4().hex + '.glb')
                # Work and destination may be on different drives.
                try:
                    os.link(baseline, baseline_preview)
                except OSError:
                    try:
                        shutil.copyfile(baseline, baseline_preview)
                    except BaseException:
                        baseline_preview.unlink(missing_ok=True)
                        raise
            try:
                os.replace(result,destination)
            except BaseException:
                if baseline_preview is not None:
                    baseline_preview.unlink(missing_ok=True)
                raise
            summary['reference_preview'] = str(baseline_preview) if baseline_preview else preview
            summary['preview']=preview
            if notify_done: emit('done',result=summary)
            return summary
        finally:
            scene.close()


def _report_target(report, source, destination, work=None, overwrite=False):
    """Validate the sidecar before CAD work and again before atomic publish."""
    target=Path(report).resolve()
    protected=[Path(source).resolve(),Path(destination).resolve()]
    if work:protected.append((Path(work)/'preview.glb').resolve())
    for path in protected:
        same=target==path
        if not same and target.exists() and path.exists():
            same=os.path.samefile(target,path)
        if same:raise ValueError('报告路径不能覆盖源模型、转换输出或预览文件。')
    if target.exists() and not overwrite:
        raise FileExistsError('报告文件已存在；请更换报告路径或明确使用 --overwrite。')
    if target.exists() and not target.is_file():raise ValueError('报告路径必须是文件。')
    return target


def _write_report(report, result, source, destination, work=None, overwrite=False):
    target=_report_target(report,source,destination,work,overwrite)
    target.parent.mkdir(parents=True,exist_ok=True)
    staging=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',prefix='.forgebridge-report-',suffix='.tmp',dir=target.parent,delete=False) as stream:
            staging=Path(stream.name)
            json.dump(result,stream,ensure_ascii=False,indent=2)
            stream.flush()
        _report_target(report,source,destination,work,overwrite)
        os.replace(staging,target)
    finally:
        if staging is not None and staging.exists():staging.unlink()


def main():
    p=argparse.ArgumentParser(description='STEP/STP → GLB/FBX 离线转换')
    p.add_argument('source');p.add_argument('destination');p.add_argument('--linear',type=float,default=.1)
    p.add_argument('--angle',type=float,default=12.);p.add_argument('--overwrite',action='store_true')
    p.add_argument('--retain-ratio',type=float,default=1.,help='网格三角面保留比例 0.01–1.00，1 保留基础网格，0.10 目标保留 10%%。实际值随模型而变化。')
    p.add_argument('--surface-angle',type=float,default=0.,help='所选曲面的采样角度，0 跟随比例，手动范围 1–90 度。')
    p.add_argument('--small-feature-mm',type=float,default=0.,help='小特征阈值（毫米），0 关闭。')
    p.add_argument('--small-feature-angle',type=float,default=35.,help='低于尺寸阈值时可采用的粗角度。')
    p.add_argument('--work');p.add_argument('--report')
    p.add_argument('--diagnostics',help=argparse.SUPPRESS)
    p.add_argument('--up',choices=['z','y'],default='z',help='CAD 文件的向上轴；输出统一为 Y 向上')
    p.add_argument('--polygon-mode',choices=MODES,default='triangles',help='triangles 全三角面，FBX 另支持 quads_triangles 四边面和三角面、ngons 允许多边面。quads 为旧版全四边细分。')
    p.add_argument('--fbx-blender-compatible',action='store_true',help='FBX 的 Blender 兼容变换；部分节点前增加辅助节点，保留源零件身份与物理装配。')
    a=p.parse_args()
    try:
        if a.report:_report_target(a.report,a.source,a.destination,a.work,a.overwrite)
        result=convert(a.source,a.destination,a.linear,a.angle,a.overwrite,a.work,a.up,a.diagnostics,a.fbx_blender_compatible,a.polygon_mode,a.retain_ratio,surface_angle=a.surface_angle,small_feature_mm=a.small_feature_mm,small_feature_angle=a.small_feature_angle)
        if a.report:_write_report(a.report,result,a.source,a.destination,a.work,a.overwrite)
        return 0
    except Exception as e:
        emit('error',message=str(e))
        import traceback
        traceback.print_exc(file=sys.stderr)
        return 1

if __name__=='__main__': sys.exit(main())
