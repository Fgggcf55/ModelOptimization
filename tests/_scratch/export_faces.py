"""Write every CAD face of one definition as its own STEP root.

MoI meshes each root independently, so one MoI run on this file yields a
per-face sample of its meshing rule: the same 31 faces the paver has to
reproduce, meshed by the thing we are trying to match.  The faces are walked in
the same order `_faces` uses, so root N is face N.

    python tests/_scratch/export_faces.py 9 out.stp
"""
import sys
from pathlib import Path

sys.path.insert(0, "app")

from OCP.BRep import BRep_Builder
from OCP.Interface import Interface_Static
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
from OCP.TopAbs import TopAbs_FACE
from OCP.TopoDS import TopoDS, TopoDS_Compound
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from forgebridge import cad_source
from forgebridge.cad_cells import _children

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")


def main():
    ident = int(sys.argv[1])
    out = Path(sys.argv[2])
    doc, label = cad_source.read_definition(STORE / f"{ident}.xbf")
    shape = XCAFDoc_ShapeTool.GetShape_s(label)
    Interface_Static.SetCVal_s("xstep.cascade.unit", "MM")
    builder = BRep_Builder()
    writer = STEPControl_Writer()
    n = 0
    for f in _children(shape, TopAbs_FACE, TopoDS.Face_s):
        comp = TopoDS_Compound()
        builder.MakeCompound(comp)
        builder.Add(comp, f)
        writer.Transfer(comp, STEPControl_AsIs)
        n += 1
    print("roots:", n)
    out.parent.mkdir(parents=True, exist_ok=True)
    writer.Write(str(out))
    print(out, out.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
