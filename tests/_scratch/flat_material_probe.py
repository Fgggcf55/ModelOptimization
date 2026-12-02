"""Scratch: 只清 ColorTool 里登记的 5 个颜色标签，验证 primitive 归一到 1。

    python tests/_scratch/flat_material_probe.py 11
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))

STORE = HERE.parent / "runs/hull4/out/USSnathonjames01assem.glb.cad"


def count(path):
    import json
    import struct
    raw = Path(path).read_bytes()
    off = 12
    while off < len(raw):
        length, kind = struct.unpack_from("<II", raw, off)
        if kind == 0x4E4F534A:
            doc = json.loads(raw[off + 8: off + 8 + length].decode("utf-8"))
            acc = doc.get("accessors", [])
            out = []
            for m in doc.get("meshes", []):
                tris = sum(acc[p["indices"]]["count"] // 3 for p in m["primitives"])
                verts = sum(acc[p["attributes"]["POSITION"]]["count"] for p in m["primitives"])
                out.append((m.get("name", ""), len(m["primitives"]),
                            [p.get("material") for p in m["primitives"]], tris, verts))
            return out, len(doc.get("materials", []))
        off += 8 + length
    return [], 0


def write(doc, out):
    from OCP.RWGltf import RWGltf_CafWriter
    from OCP.TColStd import TColStd_IndexedDataMapOfStringString
    from OCP.Message import Message_ProgressRange
    from OCP.TCollection import TCollection_AsciiString
    w = RWGltf_CafWriter(TCollection_AsciiString(str(out)), True)
    w.SetMergeFaces(True)
    return w.Perform(doc, TColStd_IndexedDataMapOfStringString(), Message_ProgressRange())


def strip(doc):
    from OCP.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_ColorSurf, XCAFDoc_ColorGen, XCAFDoc_ColorCurv
    from OCP.TDF import TDF_LabelSequence
    ct = XCAFDoc_DocumentTool.ColorTool_s(doc.Main())
    ls = TDF_LabelSequence()
    ct.GetColors(ls)
    gone = 0
    for i in range(1, ls.Length() + 1):
        for t in (XCAFDoc_ColorSurf, XCAFDoc_ColorGen, XCAFDoc_ColorCurv):
            if ct.UnSetColor(ls.Value(i), t):
                gone += 1
    return ls.Length(), gone


def main():
    want = int(sys.argv[1]) if len(sys.argv) > 1 else 11
    import math
    from forgebridge.cad_source import read_definition, shape_roots
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    doc, label = read_definition(STORE / f"{want}.xbf")
    shape = shape_roots(doc)[0].GetShape_s(label)
    BRepMesh_IncrementalMesh(shape, .1, False, math.radians(12.), False)
    out = HERE / "_out"
    out.mkdir(parents=True, exist_ok=True)
    a, b = out / f"flat{want}_before.glb", out / f"flat{want}_after.glb"
    print("write before", write(doc, a))
    print("before", count(a))
    print("strip", strip(doc))
    print("write after", write(doc, b))
    print("after", count(b))


if __name__ == "__main__":
    main()
