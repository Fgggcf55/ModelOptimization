"""Extract one named part (optionally the Nth instance) into a standalone STEP."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'app'))
from OCP.TDF import TDF_Label, TDF_LabelSequence, TDF_Tool
from OCP.XCAFDoc import XCAFDoc_DocumentTool
from OCP.TCollection import TCollection_AsciiString
from OCP.TDataStd import TDataStd_Name
from OCP.TopExp import TopExp_Explorer
from OCP.TopAbs import TopAbs_FACE
from OCP.STEPControl import STEPControl_Writer, STEPControl_AsIs
from OCP.Interface import Interface_Static
from forgebridge.cad_source import read_step


def name_of(label):
    a = TDataStd_Name()
    if label.FindAttribute(TDataStd_Name.GetID_s(), a):
        return a.Get().ToExtString()
    v = TCollection_AsciiString()
    TDF_Tool.Entry_s(label, v)
    return v.ToCString()


def faces(shape):
    it, n = TopExp_Explorer(shape, TopAbs_FACE), 0
    while it.More():
        n += 1
        it.Next()
    return n


def main():
    src, target, out = sys.argv[1], sys.argv[2], sys.argv[3]
    want = int(sys.argv[4]) if len(sys.argv) > 4 else None
    doc, _ = read_step(Path(src), lambda *a, **k: None)
    tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    roots = TDF_LabelSequence()
    tool.GetFreeShapes(roots)
    found = []

    def walk(label):
        ref = TDF_Label()
        if tool.GetReferredShape_s(label, ref):
            walk(ref)
            return
        kids = TDF_LabelSequence()
        if tool.GetComponents_s(label, kids):
            for i in range(1, kids.Length()+1):
                walk(kids.Value(i))
            return
        if name_of(label) == target:
            found.append(label)

    for i in range(1, roots.Length()+1):
        walk(roots.Value(i))
    print('instances of %s: %d -> face counts %s' % (target, len(found), [faces(tool.GetShape_s(l)) for l in found]))
    if not found:
        raise SystemExit('part not found')
    if want is not None:
        pick = [l for l in found if faces(tool.GetShape_s(l)) == want]
        if not pick:
            raise SystemExit('no instance with %d faces' % want)
        label = pick[0]
    else:
        label = found[0]
    shape = tool.GetShape_s(label)
    w = STEPControl_Writer()
    Interface_Static.SetCVal_s('xstep.cascade.unit', 'MM')
    w.Transfer(shape, STEPControl_AsIs)
    w.Write(out)
    print('wrote %s faces=%d' % (out, faces(shape)))


main()
