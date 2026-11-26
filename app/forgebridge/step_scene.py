"""Prepare one full-resolution, occurrence-preserving source mesh for display and export."""
from pathlib import Path
import time


def prepare_scene(source, glb, linear, angle, up, diagnostics, cad_surfaces, emit):
    emit('progress',percent=3,message='加载模型')
    from OCP.TCollection import TCollection_ExtendedString,TCollection_AsciiString
    from OCP.XCAFDoc import XCAFDoc_DocumentTool
    from OCP.TDF import TDF_LabelSequence
    from OCP.RWGltf import RWGltf_CafWriter
    from OCP.TColStd import TColStd_IndexedDataMapOfStringString
    from OCP.Message import Message_ProgressRange
    from .cad_source import read_step
    import gc
    doc, read_seconds = read_step(source, emit)
    if diagnostics:
        from OCP.XCAFApp import XCAFApp_Application
        from OCP.BinXCAFDrivers import BinXCAFDrivers
        app=XCAFApp_Application.GetApplication_s();BinXCAFDrivers.DefineFormat_s(app)
        Path(diagnostics).mkdir(parents=True,exist_ok=True)
        app.SaveAs(doc,TCollection_ExtendedString(str(Path(diagnostics)/'source.xbf'),True))
    tool=XCAFDoc_DocumentTool.ShapeTool_s(doc.Main());roots=TDF_LabelSequence();tool.GetFreeShapes(roots)
    if not roots.Length(): raise ValueError('STEP 文件没有可转换的实体。')
    t=time.perf_counter()
    from .meshing import mesh_document
    cad_candidates = {} if cad_surfaces is not None else None
    audit=mesh_document(tool,roots,linear,angle,emit,diagnostics,cad_candidates)
    audit['scope']='pre_simplification_cad_tessellation'
    faces,missing=audit['unique_cad_faces'],audit['missing_faces']
    if missing:raise ValueError(f'{missing} / {faces} 个独立曲面网格化失败；部件：'+', '.join(dict.fromkeys(x['part'] for x in audit['failed_faces']))[:500])
    if audit.get('unresolved_witnessed_partial_faces',0):
        raise ValueError(f"{audit['unresolved_witnessed_partial_faces']} 个已有网格的平面检测到缺片，未能安全修复；请查看网格诊断。")
    mesh_seconds=time.perf_counter()-t
    emit('progress',percent=74,message='准备场景树和显示网格')
    writer=RWGltf_CafWriter(TCollection_AsciiString(str(glb)),True)
    writer.SetMergeFaces(True)
    if not writer.Perform(doc,TColStd_IndexedDataMapOfStringString(),Message_ProgressRange()): raise RuntimeError('GLB 写入失败。')
    # CAD is no longer needed. Release it before validating/packing the mesh.
    del writer,tool,roots,doc
    gc.collect()
    from .glb import normalize_axes
    normalize_axes(glb,up)
    if cad_candidates:
        from .cad_cells import bind
        from .glb import Scene
        scene = Scene(glb)
        try:
            cad_surfaces.update(bind(scene, cad_candidates))
        finally:
            scene.close()
    return dict(read_seconds=read_seconds, mesh_seconds=mesh_seconds, audit=audit,
                source_bytes=source.stat().st_size, up=up)
