"""Write one cached definition out as a standalone STEP (for the MoI oracle)."""
import sys
from pathlib import Path

sys.path.insert(0, "app")

from OCP.Interface import Interface_Static
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.TDocStd import TDocStd_Document
from forgebridge import cad_source

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")


def main():
    ident = int(sys.argv[1])
    out = Path(sys.argv[2])
    doc, label = cad_source.read_definition(STORE / f"{ident}.xbf")
    shape = XCAFDoc_ShapeTool.GetShape_s(label)
    Interface_Static.SetCVal_s("xstep.cascade.unit", "MM")
    writer = STEPControl_Writer()
    writer.Transfer(shape, STEPControl_AsIs)
    out.parent.mkdir(parents=True, exist_ok=True)
    writer.Write(str(out))
    print(out, out.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
