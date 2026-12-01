"""Pull one named component out of the 282 MB assembly so it can be tested alone.

The assembly is 438 nodes and 102k CAD faces; re-reading it for every experiment
costs minutes.  This walks the XCAF document exactly the way
``cad_source.describe_assembly`` does, finds the instance whose name matches, and
writes just that shape as a standalone STEP.

    python tests/_scratch/big_extract.py NAUO1 D:/moi_capture/_big/nauo1.stp
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, "app")

from OCP.BRepBndLib import BRepBndLib  # noqa: E402
from OCP.Bnd import Bnd_Box  # noqa: E402
from OCP.IFSelect import IFSelect_RetDone  # noqa: E402
from OCP.Interface import Interface_Static  # noqa: E402
from OCP.STEPCAFControl import STEPCAFControl_Reader  # noqa: E402
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer  # noqa: E402
from OCP.TCollection import TCollection_ExtendedString  # noqa: E402
from OCP.TDataStd import TDataStd_Name  # noqa: E402
from OCP.TDF import TDF_LabelSequence  # noqa: E402
from OCP.TDocStd import TDocStd_Document  # noqa: E402
from OCP.TopAbs import TopAbs_FACE  # noqa: E402
from OCP.TopExp import TopExp  # noqa: E402
from OCP.TopTools import TopTools_IndexedMapOfShape  # noqa: E402
from OCP.XCAFDoc import XCAFDoc_DocumentTool  # noqa: E402
from OCP.XCAFPrs import XCAFPrs_DocumentExplorer  # noqa: E402
from OCP.XCAFApp import XCAFApp_Application  # noqa: E402

SRC = "C:/Users/12345/Desktop/USSnathonjames01assem.STEP"


def label_name(label):
    attr = TDataStd_Name()
    return attr.Get().ToExtString() if label.FindAttribute(TDataStd_Name.GetID_s(), attr) else ""


def main():
    want = sys.argv[1] if len(sys.argv) > 1 else "NAUO1"
    out = Path(sys.argv[2] if len(sys.argv) > 2 else "D:/moi_capture/_big/nauo1.stp")
    out.parent.mkdir(parents=True, exist_ok=True)

    Interface_Static.SetCVal_s("xstep.cascade.unit", "MM")
    reader = STEPCAFControl_Reader()
    reader.SetColorMode(True)
    reader.SetNameMode(True)
    reader.SetLayerMode(True)
    t0 = time.perf_counter()
    if reader.ReadFile(SRC) != IFSelect_RetDone:
        raise SystemExit("read failed")
    doc = TDocStd_Document(TCollection_ExtendedString("BinXCAF"))
    if not reader.Transfer(doc):
        raise SystemExit("transfer failed")
    print("read+transfer %.1f s" % (time.perf_counter() - t0), flush=True)

    tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    roots = TDF_LabelSequence()
    tool.GetFreeShapes(roots)
    print("roots %d" % roots.Length(), flush=True)

    hits = []
    explorer = XCAFPrs_DocumentExplorer(doc, 0)
    while explorer.More():
        n = explorer.Current()
        ref_name, inst_name = label_name(n.RefLabel), label_name(n.Label)
        if not n.IsAssembly and want in (inst_name, ref_name):
            shape = tool.GetShape_s(n.RefLabel)
            faces = TopTools_IndexedMapOfShape()
            TopExp.MapShapes_s(shape, TopAbs_FACE, faces)
            hits.append((inst_name, ref_name, shape, faces.Extent()))
            print("  hit inst %-10s ref %-22s faces %d" % (inst_name, ref_name, faces.Extent()),
                  flush=True)
        explorer.Next()
    if not hits:
        print("no component named %r" % want)
        return 1

    name, ref, shape, nfaces = max(hits, key=lambda h: h[3])
    box = Bnd_Box()
    BRepBndLib.Add_s(shape, box)
    x0, y0, z0, x1, y1, z1 = box.Get()
    print("chosen %s (%s): %d faces, %.1f x %.1f x %.1f mm"
          % (name, ref, nfaces, x1 - x0, y1 - y0, z1 - z0), flush=True)

    writer = STEPControl_Writer()
    writer.Transfer(shape, STEPControl_AsIs)
    writer.Write(str(out))
    print("wrote %s  %.1f MB" % (out, out.stat().st_size / 1e6), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
