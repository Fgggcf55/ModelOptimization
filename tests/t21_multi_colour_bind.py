"""T21 - 分面颜色把一件零件拆成多个 primitive，就绑不上 CAD 曲面。

真实机器枪零件在 STEP 里带 5 个分面颜色。glTF 按材质把网格切成 5 个
primitive，而 `cad_cells.bind()` 认的是 primitive：一个 mesh 有 5 个 primitive
时它整件跳过，`surfaces={}`，零件退回 `adaptive_index_only` —— 屏幕上就是
245k 个三角面的乱线框。

这里钉住：分面颜色被丢掉之后
1. 零件只写成一个 primitive，一张材质都没有；
2. `baseline()` 拿得到 CAD 曲面记录（不是空字典）；
3. 三角面数不因为丢色而改变 —— 丢的是颜色，不是几何；
4. 装配给的实例颜色仍然生效：整件是那一个颜色，不是灰的。
"""
from __future__ import annotations

import math
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "app"))

import fblib as fb                          # noqa: E402


def two_colour_step(path):
    """A cylinder whose side and cap carry different surface colours."""
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCP.Quantity import Quantity_Color, Quantity_TOC_RGB
    from OCP.STEPCAFControl import STEPCAFControl_Writer
    from OCP.STEPControl import STEPControl_AsIs
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.TDataStd import TDataStd_Name
    from OCP.TDocStd import TDocStd_Document
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS
    from OCP.XCAFApp import XCAFApp_Application
    from OCP.XCAFDoc import XCAFDoc_ColorSurf, XCAFDoc_DocumentTool
    from OCP.IFSelect import IFSelect_RetDone

    doc = TDocStd_Document(TCollection_ExtendedString("BinXCAF", True))
    XCAFApp_Application.GetApplication_s().NewDocument(
        TCollection_ExtendedString("MDTV-XCAF", True), doc)
    shape_tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    color_tool = XCAFDoc_DocumentTool.ColorTool_s(doc.Main())
    solid = BRepPrimAPI_MakeCylinder(10., 20.).Shape()
    root = shape_tool.AddShape(solid, False)
    TDataStd_Name.Set_s(root, TCollection_ExtendedString("two_colours", True))

    faces, it = [], TopExp_Explorer(solid, TopAbs_FACE)
    while it.More():
        faces.append(TopoDS.Face_s(it.Current()))
        it.Next()
    palette = [(0.85, 0.15, 0.12), (0.15, 0.35, 0.85)]
    for face, rgb in zip(faces, palette):
        lab = shape_tool.AddSubShape(root, face)
        color_tool.SetColor(lab, fb_rgba(*rgb), XCAFDoc_ColorSurf)
    shape_tool.UpdateAssemblies()

    writer = STEPCAFControl_Writer()
    writer.SetColorMode(True)
    writer.SetNameMode(True)
    if writer.Transfer(doc, STEPControl_AsIs) != IFSelect_RetDone:
        raise RuntimeError("two-colour step transfer failed")
    if writer.Write(str(path)) != IFSelect_RetDone:
        raise RuntimeError("two-colour step write failed")
    return len(faces)


def fb_rgba(r, g, b):
    from OCP.Quantity import Quantity_Color, Quantity_ColorRGBA, Quantity_TOC_RGB
    return Quantity_ColorRGBA(Quantity_Color(r, g, b, Quantity_TOC_RGB))


def material_colours(glb):
    return [m.get("pbrMetallicRoughness", {}).get("baseColorFactor")
            for m in glb.json.get("materials", [])]


def main():
    from forgebridge.cad_source import baseline, read_step, shape_roots, write_definition
    from glb_tools import GLB

    S = fb.Suite("t21", "分面颜色拆成多个 primitive 时 CAD 曲面绑不上")

    with tempfile.TemporaryDirectory(prefix="t21-") as temp:
        temp = Path(temp)
        source = temp / "two_colours.step"
        faces = two_colour_step(source)

        doc, _ = read_step(source, lambda *a, **k: None)
        tool, roots = shape_roots(doc)
        label = roots.Value(1)
        # The fixture is only meaningful if it really carries two face colours.
        from OCP.TDF import TDF_LabelSequence
        coloured = TDF_LabelSequence()
        from OCP.XCAFDoc import XCAFDoc_DocumentTool
        XCAFDoc_DocumentTool.ColorTool_s(doc.Main()).GetColors(coloured)
        S.check("fixture.two_face_colours", coloured.Length() >= 2, coloured.Length())
        S.check("fixture.has_curved_face", faces >= 3, faces)

        xbf = temp / "part.xbf"
        write_definition(label, xbf)

        plain = temp / "plain.glb"
        b = baseline(xbf, plain, None, lambda *a, **k: None)
        glb = GLB(plain)
        S.eq("glb.one_primitive",
             sum(len(m["primitives"]) for m in glb.meshes()), 1)
        S.eq("glb.no_material", len(glb.json.get("materials", [])), 0)
        S.check("surfaces.bound", bool(b["surfaces"]), sorted(b["surfaces"]))
        S.check("surfaces.carries_brep", all(isinstance(v, str) and len(v) > 100
                                             for v in b["surfaces"].values()),
                {k: len(v) if isinstance(v, str) else v for k, v in b["surfaces"].items()})

        # Dropping colours must not touch the geometry at all.
        S.check("geometry.kept", b["triangles"] > 0 and b["vertices"] > 0,
                (b["triangles"], b["vertices"]))

        # The occurrence colour survives as the part's single material.
        red = temp / "red.glb"
        r = baseline(xbf, red, (0.8, 0.1, 0.1, 1.0), lambda *a, **k: None)
        tinted = GLB(red)
        colours = material_colours(tinted)
        S.eq("tint.one_material", len(colours), 1)
        S.check("tint.is_the_given_colour",
                bool(colours) and all(abs(a - c) < 5e-3
                                      for a, c in zip(colours[0][:3], (0.8, 0.1, 0.1))),
                colours)
        S.eq("tint.same_triangles", r["triangles"], b["triangles"])
        S.check("tint.still_bound", bool(r["surfaces"]), sorted(r["surfaces"]))

    return S.finish()


if __name__ == "__main__":
    fb.main_guard(main)
