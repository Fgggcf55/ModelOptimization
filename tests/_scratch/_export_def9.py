"""Write one definition from the capture store out as a standalone STEP.

The product CLI can only reach the CAD path through a STEP file it converts itself, so
the hull4 gate on the real chain needs definition 9 as a file.  Reading it back and
counting faces tells us whether the round trip kept the shape the capture measured.
"""
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")

from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_Reader, STEPControl_Writer, STEPControl_AsIs
from OCP.TopAbs import TopAbs_FACE
from OCP.TopoDS import TopoDS
from OCP.XCAFDoc import XCAFDoc_ShapeTool

from forgebridge import cad_cells as C, cad_source

IDENT = int(sys.argv[1] if len(sys.argv) > 1 else 9)
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else "tests/_scratch/_hull4_def9/def9.step")
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")

_, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)

OUT.parent.mkdir(parents=True, exist_ok=True)
writer = STEPControl_Writer()
writer.Transfer(shape, STEPControl_AsIs)
writer.Write(str(OUT))
print("wrote %s (%d bytes)" % (OUT, OUT.stat().st_size))

reader = STEPControl_Reader()
if reader.ReadFile(str(OUT)) != IFSelect_RetDone:
    raise SystemExit("cannot read back %s" % OUT)
reader.TransferRoots()
back = reader.OneShape()
print("faces: source %d, read back %d"
      % (len(C._children(shape, TopAbs_FACE, TopoDS.Face_s)),
         len(C._children(back, TopAbs_FACE, TopoDS.Face_s))))
