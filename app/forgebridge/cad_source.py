"""Exact XCAF geometry and assembly occurrences. Import never invokes a mesher."""
from pathlib import Path
import time

from OCP.TCollection import TCollection_ExtendedString, TCollection_AsciiString
from OCP.TDocStd import TDocStd_Document
from OCP.TDF import TDF_LabelSequence, TDF_Tool
from OCP.TDataStd import TDataStd_Name
from OCP.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_Editor, XCAFDoc_ColorSurf, XCAFDoc_ColorGen
from OCP.XCAFPrs import XCAFPrs_DocumentExplorer
from OCP.Quantity import Quantity_ColorRGBA


def ext(value):
    return TCollection_ExtendedString(str(value), True)


def document():
    return TDocStd_Document(ext('BinXCAF'))


def read_step(source, notify):
    from OCP.STEPCAFControl import STEPCAFControl_Reader
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.Interface import Interface_Static
    doc = document()
    reader = STEPCAFControl_Reader()
    Interface_Static.SetCVal_s('xstep.cascade.unit', 'MM')
    reader.SetColorMode(True)
    reader.SetNameMode(True)
    reader.SetLayerMode(True)
    notify('progress', percent=8, message='读取 STEP 装配与原始 CAD 曲面')
    started = time.perf_counter()
    if reader.ReadFile(str(source)) != IFSelect_RetDone:
        raise ValueError('STEP 读取失败，文件可能损坏或格式不受支持。')
    if not reader.Transfer(doc):
        raise ValueError('STEP 几何转换失败。')
    reader.Reader().WS().ClearData(1)
    return doc, time.perf_counter()-started


def shape_roots(doc):
    tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    roots = TDF_LabelSequence()
    tool.GetFreeShapes(roots)
    return tool, roots


def label_name(label):
    attr = TDataStd_Name()
    return attr.Get().ToExtString() if label.FindAttribute(TDataStd_Name.GetID_s(), attr) else ''


def generated_occurrence(name):
    """A name OCCT invented because the STEP file left the occurrence unnamed.

    ``NAUO`` is the assembler's "next assembly usage occurrence" placeholder, and
    270 is its running index, not part of the part's identity: the same number is
    reused under every parent (Hull4 appears twice as NAUO270).  Nobody types it;
    it must never reach a tree row or an exported node.
    """
    return name.startswith('NAUO') and name[4:].isdigit()


class UndiscretizedPart(ValueError):
    """A part whose CAD surfaces could not be fully discretised."""

    def __init__(self, message, *, part='', faces=0):
        super().__init__(message)
        self.part = part
        self.faces = faces


def _rgba(color):
    rgb = color.GetRGB()
    return [rgb.Red(), rgb.Green(), rgb.Blue(), color.Alpha()]


def write_definition(label, path):
    from OCP.BinXCAFDrivers import BinXCAFDrivers_DocumentStorageDriver
    from OCP.PCDM import PCDM_SS_OK
    from OCP.XCAFApp import XCAFApp_Application
    doc = document()
    doc.Open(XCAFApp_Application.GetApplication_s())
    XCAFDoc_DocumentTool.SetLengthUnit_s(doc, .001)
    if not XCAFDoc_Editor.Extract_s(label, XCAFDoc_DocumentTool.ShapeTool_s(doc.Main()).Label()):
        raise ValueError('无法保存 CAD 部件：'+label_name(label))
    writer = BinXCAFDrivers_DocumentStorageDriver()
    writer.SetFormat(ext('BinXCAF'))
    writer.Write(doc, ext(path))
    if writer.GetStoreStatus() != PCDM_SS_OK:
        raise OSError('无法写入 CAD 游览缓存：'+str(path))


def read_definition(path):
    from OCP.BinXCAFDrivers import BinXCAFDrivers_DocumentRetrievalDriver
    from OCP.XCAFApp import XCAFApp_Application
    from OCP.PCDM import PCDM_RS_OK
    doc = document()
    reader = BinXCAFDrivers_DocumentRetrievalDriver()
    reader.Read(ext(path), doc, XCAFApp_Application.GetApplication_s())
    if reader.GetStatus() != PCDM_RS_OK:
        raise ValueError('CAD 部件缓存无法读取：'+Path(path).name)
    tool, roots = shape_roots(doc)
    if roots.Length() != 1:
        raise ValueError('CAD 部件缓存缺少独立几何。')
    return doc, roots.Value(1)


def styled_definition(label, rgba):
    """Apply an occurrence's surface colour while keeping its explicit face colours."""
    doc = document()
    target = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main()).Label()
    if not XCAFDoc_Editor.Extract_s(label, target):
        raise ValueError('无法读取部件的实例颜色。')
    _, roots = shape_roots(doc)
    root = roots.Value(1)
    XCAFDoc_DocumentTool.ColorTool_s(doc.Main()).SetColor(root, Quantity_ColorRGBA(*rgba), XCAFDoc_ColorSurf)
    return doc, root


def flatten_colors(doc, label, color=None):
    """One material per part: the glTF splits a mesh into a primitive per colour,
    and a primitive -- not a mesh -- is what a CAD surface list binds to.  A part
    whose faces carry different colours therefore arrives as several primitives
    and binds to nothing, dropping the whole part onto plain triangle decimation.
    Face colours are dropped here; the part keeps the occurrence colour it was
    given, so it still draws in its own single colour."""
    from OCP.XCAFDoc import XCAFDoc_ColorCurv
    from OCP.TDF import TDF_LabelSequence
    tool = XCAFDoc_DocumentTool.ColorTool_s(doc.Main())
    colored = TDF_LabelSequence()
    tool.GetColors(colored)
    for i in range(1, colored.Length()+1):
        for kind in (XCAFDoc_ColorSurf, XCAFDoc_ColorGen, XCAFDoc_ColorCurv):
            tool.UnSetColor(colored.Value(i), kind)
    if color:
        tool.SetColor(label, Quantity_ColorRGBA(*color), XCAFDoc_ColorSurf)


def _body_span(shape):
    from math import dist
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopAbs import TopAbs_SHELL, TopAbs_FACE
    # Measure each connected shell in its definition frame. Space between
    # separate bodies or distant instances must not coarsen unrelated details.
    it=TopExp_Explorer(shape,TopAbs_SHELL)
    if not it.More():
        it=TopExp_Explorer(shape,TopAbs_FACE)
    span=0.
    while it.More():
        b=Bnd_Box()
        BRepBndLib.Add_s(it.Current(),b,False)
        if not b.IsVoid() and not b.IsOpen():
            coords=b.Get()
            span=max(span,dist(coords[:3],coords[3:])*.001)
        it.Next()
    return span


def describe_assembly(source, folder, notify):
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp
    from OCP.TopTools import TopTools_IndexedMapOfShape
    doc, elapsed = read_step(source, notify)
    tool, roots = shape_roots(doc)
    if not roots.Length():
        raise ValueError('STEP 文件缺少可显示的 CAD 对象。')
    explorer = XCAFPrs_DocumentExplorer(doc, 0)
    rows, definitions, stack = [], {}, []
    scales={}
    largest=0.
    while explorer.More():
        n = explorer.Current()
        depth = explorer.CurrentDepth()
        node = len(rows)
        ref_name, inst_name = label_name(n.RefLabel), label_name(n.Label)
        if inst_name.startswith('=>['):
            # A reference path, not a name: fall back to the referenced product.
            inst_name = ''
        elif generated_occurrence(inst_name):
            # Hull4's two occurrences both arrive as "NAUO270".  The product name is
            # the name the part has in the STEP and the one MoI shows; keep the
            # generator's name only for an assembly node that has no product name.
            inst_name = ref_name or inst_name
        # SolidWorks shows a component as "<part>-<instance>"; STEP keeps the part
        # name on the referenced label and the running index on the occurrence.
        if inst_name.isdecimal():
            name = f'{ref_name}-{inst_name}' if ref_name else f'部件 {inst_name}'
        else:
            name = inst_name or ref_name or f'部件 {node+1}'
        tr = n.LocalTrsf.Transformation()
        matrix = [tr.Value(i,j) for i in range(1,4) for j in range(1,5)]
        row = dict(id=node, parent=stack[depth-1] if depth else None, name=name, local=matrix,
                   definition=None, cad_faces=0, reference_name=ref_name)
        if not n.IsAssembly:
            entry = TCollection_AsciiString()
            TDF_Tool.Entry_s(n.RefLabel, entry)
            key = entry.ToCString()
            if key not in definitions:
                part = len(definitions)
                faces = TopTools_IndexedMapOfShape()
                TopExp.MapShapes_s(tool.GetShape_s(n.RefLabel), TopAbs_FACE, faces)
                write_definition(n.RefLabel, folder/f'{part}.xbf')
                definitions[key] = part, faces.Extent(), _body_span(tool.GetShape_s(n.RefLabel))
            row['definition'], row['cad_faces'], span = definitions[key]
            scale=abs(n.Location.Transformation().ScaleFactor())
            part=row['definition']
            scales[part]=max(scales.get(part,0.),scale)
            largest=max(largest,span*scale)
            if n.Style.IsSetColorSurf():
                color = n.Style.GetColorSurfRGBA()
                own = Quantity_ColorRGBA()
                has = any(XCAFDoc_DocumentTool.ColorTool_s(doc.Main()).GetColor_s(n.RefLabel, kind, own)
                          for kind in (XCAFDoc_ColorSurf, XCAFDoc_ColorGen))
                if not has or not own.IsEqual(color):
                    row['color'] = _rgba(color)
        rows.append(row)
        stack[depth:] = [node]
        if node and node % 150 == 0:
            notify('progress', percent=45, message=f'建立 CAD 场景树 · {node} 个节点')
        explorer.Next()
    if not definitions:
        raise ValueError('装配没有可显示的部件。')
    counts = {}
    for row in rows:
        counts[(row['parent'], row['name'])] = counts.get((row['parent'], row['name']), 0) + 1
    seen = {}
    for row in rows:
        key = (row['parent'], row['name'])
        if counts[key] > 1:
            seen[key] = seen.get(key, 0) + 1
            row['name'] = f"{row['name']}-{seen[key]}"
    for row in rows:
        if row['definition'] is not None:
            row['reference_span']=largest/max(scales[row['definition']],1e-30)
    return rows, elapsed


def baseline(part, out, color, notify, name=''):
    """Only an explicit part conversion or whole-assembly export enters here."""
    from OCP.RWGltf import RWGltf_CafWriter
    from OCP.TColStd import TColStd_IndexedDataMapOfStringString
    from OCP.Message import Message_ProgressRange
    from .meshing import mesh_document
    from .cad_cells import bind
    from .glb import Scene, normalize_axes
    from .output_quality import audit, require_valid_structure
    doc, label = read_definition(part)
    XCAFDoc_DocumentTool.SetLengthUnit_s(doc, .001)
    flatten_colors(doc, label, color)
    tool, roots = shape_roots(doc)
    candidates = {}
    res = mesh_document(tool, roots, .1, 12., notify, cad_candidates=candidates)
    broken = res['missing_faces'] + res['unresolved_witnessed_partial_faces']
    if broken:
        who = name or label_name(label) or '未命名部件'
        raise UndiscretizedPart(
            f'部件「{who}」有 {broken} 个 CAD 曲面未能完整离散', part=who, faces=broken)
    writer = RWGltf_CafWriter(TCollection_AsciiString(str(out)), True)
    writer.SetMergeFaces(True)
    if not writer.Perform(doc, TColStd_IndexedDataMapOfStringString(), Message_ProgressRange()):
        raise RuntimeError('无法生成所选部件的网格。')
    normalize_axes(out, 'y')  # part-local CAD axes, meters; apply assembly up-axis at final export
    scene = Scene(out)
    try:
        require_valid_structure(audit(scene))
        from .mesh_variants import part_rows
        parts = [row for row in part_rows(scene) if row['mesh'] is not None]
        if len(parts)!=1 or not parts[0]['triangles']:
            raise ValueError('该 CAD 部件没有可导出的曲面网格。')
        row = parts[0]
        return dict(node=row['id'], triangles=row['triangles'], vertices=row['vertices'], surfaces=bind(scene,candidates))
    finally:
        scene.close()
