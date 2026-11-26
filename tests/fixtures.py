"""Generate STEP test fixtures for ForgeBridge 0.10.0.

Run with the bundled runtime:  runtime\\python.exe fixtures.py
Writes into  <this dir>\\fixtures\\.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
from OCP.BRepBuilderAPI import (
    BRepBuilderAPI_MakeEdge,
    BRepBuilderAPI_MakeFace,
    BRepBuilderAPI_MakeWire,
)
from OCP.BRepFilletAPI import BRepFilletAPI_MakeChamfer, BRepFilletAPI_MakeFillet
from OCP.BRepOffsetAPI import BRepOffsetAPI_MakeThickSolid, BRepOffsetAPI_ThruSections
from OCP.BRepPrimAPI import (
    BRepPrimAPI_MakeBox,
    BRepPrimAPI_MakeCone,
    BRepPrimAPI_MakeCylinder,
    BRepPrimAPI_MakeSphere,
    BRepPrimAPI_MakeTorus,
)
from OCP.BRepTools import BRepTools_WireExplorer
from OCP.gp import gp_Ax1, gp_Ax2, gp_Circ, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec
from OCP.IFSelect import IFSelect_RetDone
from OCP.Quantity import Quantity_Color, Quantity_TOC_RGB
from OCP.STEPCAFControl import STEPCAFControl_Writer
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
from OCP.TCollection import TCollection_ExtendedString
from OCP.TDataStd import TDataStd_Name
from OCP.TDocStd import TDocStd_Document
from OCP.TopAbs import TopAbs_EDGE, TopAbs_WIRE
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS
from OCP.XCAFApp import XCAFApp_Application
from OCP.XCAFDoc import XCAFDoc_ColorGen, XCAFDoc_ColorSurf, XCAFDoc_DocumentTool

HERE = Path(__file__).resolve().parent
OUT = HERE / "fixtures"


def ext(text):
    return TCollection_ExtendedString(str(text), True)


def write_shape(shape, path: Path, name: str = "part"):
    writer = STEPControl_Writer()
    if writer.Transfer(shape, STEPControl_AsIs) != IFSelect_RetDone:
        raise RuntimeError("transfer failed: " + name)
    if writer.Write(str(path)) != IFSelect_RetDone:
        raise RuntimeError("write failed: " + name)
    return path


# ---------------------------------------------------------------- primitives


def box(w=100.0, d=60.0, h=30.0):
    return BRepPrimAPI_MakeBox(w, d, h).Shape()


def cylinder(r=10.0, h=40.0):
    return BRepPrimAPI_MakeCylinder(r, h).Shape()


def sphere(r=10.0):
    return BRepPrimAPI_MakeSphere(r).Shape()


def cone(r=8.0, h=30.0):
    # apex cone: exercises the pole / wrong-nappe normal paths
    return BRepPrimAPI_MakeCone(r, 0.0, h).Shape()


def torus(R=30.0, r=8.0):
    return BRepPrimAPI_MakeTorus(R, r).Shape()


def plate():
    """100x60x5 plate with 4 through holes and 1 blind hole."""
    solid = box(100.0, 60.0, 5.0)
    for cx, cy in ((15, 15), (85, 15), (15, 45), (85, 45)):
        tool = BRepPrimAPI_MakeCylinder(
            gp_Ax2(gp_Pnt(cx, cy, -1.0), gp_Dir(0, 0, 1)), 4.0, 7.0
        ).Shape()
        solid = BRepAlgoAPI_Cut(solid, tool).Shape()
    blind = BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(50, 30, 5.0), gp_Dir(0, 0, -1)), 6.0, 3.0
    ).Shape()
    return BRepAlgoAPI_Cut(solid, blind).Shape()


def slot():
    """Stadium (slot) solid: planar faces bounded by lines + two 180 deg arcs."""
    r, length = 6.0, 30.0
    wire = BRepBuilderAPI_MakeWire()
    # top line, left cap arc, bottom line, right cap arc
    from OCP.GC import GC_MakeArcOfCircle

    wire.Add(BRepBuilderAPI_MakeEdge(gp_Pnt(length, r, 0), gp_Pnt(0, r, 0)).Edge())
    wire.Add(
        BRepBuilderAPI_MakeEdge(
            GC_MakeArcOfCircle(gp_Pnt(0, r, 0), gp_Pnt(-r, 0, 0), gp_Pnt(0, -r, 0)).Value()
        ).Edge()
    )
    wire.Add(BRepBuilderAPI_MakeEdge(gp_Pnt(0, -r, 0), gp_Pnt(length, -r, 0)).Edge())
    wire.Add(
        BRepBuilderAPI_MakeEdge(
            GC_MakeArcOfCircle(
                gp_Pnt(length, -r, 0), gp_Pnt(length + r, 0, 0), gp_Pnt(length, r, 0)
            ).Value()
        ).Edge()
    )
    face = BRepBuilderAPI_MakeFace(wire.Wire()).Face()
    from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism

    return BRepPrimAPI_MakePrism(face, gp_Vec(0, 0, 10)).Shape()


def loft():
    """Ruled/BSpline loft: circle at z=0 -> square at z=40."""
    circle = gp_Circ(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), 10.0)
    w1 = BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(circle).Edge()).Wire()
    pts = [gp_Pnt(-10, -10, 40), gp_Pnt(10, -10, 40), gp_Pnt(10, 10, 40), gp_Pnt(-10, 10, 40)]
    w2 = BRepBuilderAPI_MakeWire()
    for i in range(4):
        w2.Add(BRepBuilderAPI_MakeEdge(pts[i], pts[(i + 1) % 4]).Edge())
    sections = BRepOffsetAPI_ThruSections(False, False, 1e-6)
    sections.AddWire(w1)
    sections.AddWire(w2.Wire())
    sections.Build()
    return sections.Shape()


def fillet_box():
    """Box with 4 vertical fillets (r=5) and 4 chamfers (2) on the top face."""
    solid = box(80.0, 50.0, 20.0)
    filled = BRepFilletAPI_MakeFillet(solid)
    n = 0
    it = TopExp_Explorer(solid, TopAbs_EDGE)
    while it.More():
        from OCP.BRepAdaptor import BRepAdaptor_Curve
        from OCP.GeomAbs import GeomAbs_Line

        edge = TopoDS.Edge_s(it.Current())
        curve = BRepAdaptor_Curve(edge)
        if curve.GetType() == GeomAbs_Line:
            p1 = curve.Value(curve.FirstParameter())
            p2 = curve.Value(curve.LastParameter())
            if abs(p1.Z() - p2.Z()) > 1.0:  # vertical edge
                filled.Add(5.0, edge)
                n += 1
        it.Next()
    rounded = filled.Shape() if n else solid
    cham = BRepFilletAPI_MakeChamfer(rounded)
    m = 0
    it = TopExp_Explorer(rounded, TopAbs_EDGE)
    while it.More():
        from OCP.BRepAdaptor import BRepAdaptor_Curve
        from OCP.GeomAbs import GeomAbs_Line

        edge = TopoDS.Edge_s(it.Current())
        curve = BRepAdaptor_Curve(edge)
        if curve.GetType() == GeomAbs_Line:
            p1 = curve.Value(curve.FirstParameter())
            p2 = curve.Value(curve.LastParameter())
            if abs(p1.Z() - 20.0) < 1e-6 and abs(p2.Z() - 20.0) < 1e-6:
                cham.Add(2.0, edge)
                m += 1
        it.Next()
    return cham.Shape() if m else rounded


def shell():
    """Thin-walled open box (top face removed, 1.5 mm wall)."""
    solid = box(60.0, 40.0, 25.0)
    # closing face: the z=25 face
    from OCP.BRep import BRep_Tool
    from OCP.TopAbs import TopAbs_FACE

    closing = []
    it = TopExp_Explorer(solid, TopAbs_FACE)
    while it.More():
        face = it.Current()
        p = _face_center(face)
        if abs(p.Z() - 25.0) < 1e-6:
            closing.append(face)
        it.Next()
    from OCP.TopTools import TopTools_ListOfShape

    lst = TopTools_ListOfShape()
    for face in closing:
        lst.Append(face)
    thick = BRepOffsetAPI_MakeThickSolid()
    thick.MakeThickSolidByJoin(solid, lst, -1.5, 1e-4)
    return thick.Shape()


def _face_center(face):
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    props = GProp_GProps()
    BRepGProp.SurfaceProperties_s(face, props)
    return props.CentreOfMass()


# ---------------------------------------------------------------- assemblies


def _doc():
    return TDocStd_Document(ext("MDTV-XCAF"))


def _rgba(r, g, b):
    return Quantity_Color(r, g, b, Quantity_TOC_RGB)


def _set_name(label, name):
    TDataStd_Name.Set_s(label, ext(name))


def _trsf(translate=(0, 0, 0), rotate_z=0.0, scale=1.0):
    trsf = gp_Trsf()
    if scale != 1.0:
        trsf.SetScale(gp_Pnt(0, 0, 0), scale)
    if rotate_z:
        trsf.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), rotate_z)
    trsf.SetTranslationPart(gp_Vec(*translate))
    return trsf


def write_assembly(path: Path, shapes, colors=None, subassembly=None, name="assembly",
                   extra_components=()):
    """Build a real XCAF assembly and write it as STEP AP214.

    shapes: list of (label_name, shape). subassembly: (name, [(shape_index, trsf)]).
    extra_components: [(shape_index, trsf)] placed directly under the root, so a
    definition can be shared between the sub assembly and the root.
    Structure:  root assembly
                  +- sub assembly -> its components
                  +- extra components, then every shape not used anywhere
    """
    app = XCAFApp_Application.GetApplication_s()
    doc = _doc()
    app.NewDocument(ext("MDTV-XCAF"), doc)
    shape_tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    color_tool = XCAFDoc_DocumentTool.ColorTool_s(doc.Main())
    labels = []
    for i, (label_name, shape) in enumerate(shapes):
        lab = shape_tool.AddShape(shape, False)
        _set_name(lab, label_name)
        if colors and i < len(colors) and colors[i]:
            color_tool.SetColor(lab, _rgba(*colors[i]), XCAFDoc_ColorSurf)
        labels.append(lab)
    root = shape_tool.NewShape()
    _set_name(root, name)
    used = set()
    if subassembly:
        sub_name, entries = subassembly
        sub = shape_tool.NewShape()
        _set_name(sub, sub_name)
        for idx, trsf in entries:
            shape_tool.AddComponent(sub, labels[idx], TopLoc_Location(trsf))
            used.add(idx)
        shape_tool.AddComponent(root, sub, TopLoc_Location(_trsf()))
    for idx, trsf in extra_components:
        shape_tool.AddComponent(root, labels[idx], TopLoc_Location(trsf))
        used.add(idx)
    for i, lab in enumerate(labels):
        if i not in used:
            shape_tool.AddComponent(root, lab, TopLoc_Location(_trsf()))
    shape_tool.UpdateAssemblies()
    writer = STEPCAFControl_Writer()
    writer.SetColorMode(True)
    writer.SetNameMode(True)
    writer.SetLayerMode(True)
    if writer.Transfer(doc, STEPControl_AsIs) != IFSelect_RetDone:
        raise RuntimeError("assembly transfer failed")
    if writer.Write(str(path)) != IFSelect_RetDone:
        raise RuntimeError("assembly write failed")
    return path


# ---------------------------------------------------------------- main


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    made = {}

    simple = {
        "box": box(),
        "cylinder": cylinder(),
        "sphere": sphere(),
        "cone": cone(),
        "torus": torus(),
        "plate_holes": plate(),
        "slot": slot(),
        "loft": loft(),
        "fillet_box": fillet_box(),
        "shell_box": shell(),
        "tiny_sphere": sphere(0.02),
        "big_box": box(2000.0, 1200.0, 600.0),
    }
    for name, shape in simple.items():
        path = OUT / f"{name}.step"
        write_shape(shape, path, name)
        made[name] = path.stat().st_size
        print(f"  {name:14s} {path.stat().st_size:>9,} bytes")

    # two-definition nested assembly with shared definition and colour override
    plate_shape = box(20, 10, 5)
    pin_shape = cylinder(3, 12)
    asm = OUT / "assembly.step"
    write_assembly(
        asm,
        [("NAME_PLATE_", plate_shape), ("NAME_PIN_", pin_shape)],
        colors=[(0.85, 0.2, 0.2), (0.2, 0.3, 0.85)],
        subassembly=("NAME_SUB_", [(1, _trsf((0, 0, 5))), (0, _trsf((30, 0, 0)))]),
        name="NAME_TOP_",
        extra_components=[(1, _trsf((0, 40, 0)))],
    )
    made["assembly"] = asm.stat().st_size
    print(f"  {'assembly':14s} {asm.stat().st_size:>9,} bytes")

    # same assembly with Chinese part names, encoded as ISO-10303-21 \X2\ escapes
    zh = (OUT / "assembly_zh.step")
    escaped = {
        "NAME_TOP_": "总成",
        "NAME_SUB_": "子组件",
        "NAME_PLATE_": "板",
        "NAME_PIN_": "销",
    }

    def iso_escape(text):
        return "\\X2\\" + "".join(f"{ord(c):04X}" for c in text) + "\\X0\\"

    body = asm.read_text(encoding="latin-1")
    for token, text in escaped.items():
        body = body.replace(token, iso_escape(text))
    zh.write_text(body, encoding="latin-1")
    made["assembly_zh"] = zh.stat().st_size
    print(f"  {'assembly_zh':14s} {zh.stat().st_size:>9,} bytes")

    # 120 instances of one definition, for the local-read / performance path
    grid = OUT / "assembly_many.step"
    entries = [
        (0, _trsf((10.0 * (i % 10), 10.0 * (i // 10), 0.0)))
        for i in range(120)
    ]
    write_assembly(grid, [("NAME_CELL_", box(8, 8, 4))], colors=[(0.6, 0.6, 0.62)],
                   subassembly=("NAME_GRID_", entries), name="NAME_GRIDROOT_")
    made["assembly_many"] = grid.stat().st_size
    print(f"  {'assembly_many':14s} {grid.stat().st_size:>9,} bytes")

    # dirty inputs
    raw = (OUT / "box.step").read_bytes()
    (OUT / "truncated.step").write_bytes(raw[: len(raw) // 3])
    (OUT / "empty.step").write_bytes(b"")
    (OUT / "text.step").write_bytes(b"this is not a step file\n" * 20)
    (OUT / "wrong_ext.iges").write_bytes(raw)
    print("  dirty inputs written (truncated / empty / text / wrong_ext)")

    (HERE / "fixtures.json").write_text(
        json.dumps(made, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"\n{len(made)} STEP fixtures in {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
