"""Scratch: 为什么这件零件的 CAD 曲面记录是空的（surfaces={}）。

    python tests/_scratch/surfaces_why.py 20

读应用存储里的 <def>.xbf，重新做一次 BRepMesh，再走 capture()，
把第一个失败的面和异常打出来；随后按 bind() 的规则核对 count 与签名。
"""
import base64
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))

STORE = HERE.parent / "runs/hull4/out/USSnathonjames01assem.glb.cad"


def main():
    want = int(sys.argv[1]) if len(sys.argv) > 1 else 20
    import math
    from OCP.BRep import BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.GeomAbs import GeomAbs_Plane, GeomAbs_BSplineSurface
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS
    from forgebridge.cad_source import read_definition
    from forgebridge import cad_cells as C

    doc, label = read_definition(STORE / f"{want}.xbf")
    tool, roots = __import__("forgebridge.cad_source", fromlist=["shape_roots"]).shape_roots(doc)
    shape = tool.GetShape_s(roots.Value(1))
    faces = []
    it = TopExp_Explorer(shape, TopAbs_FACE)
    while it.More():
        faces.append(TopoDS.Face_s(it.Current()))
        it.Next()
    BRepMesh_IncrementalMesh(shape, .1, False, math.radians(12.), False)
    kinds = {}
    for f in faces:
        t = BRepAdaptor_Surface(f).GetType()
        kinds[str(t)] = kinds.get(str(t), 0) + 1
    print("faces", len(faces), "kinds", kinds)

    cands = {}
    try:
        C.capture(shape, faces, cands)
        print("capture ok, groups", {k: len(v) for k, v in cands.items()})
    except C.CAD_CANDIDATE_ERRORS as exc:
        print("capture raised", type(exc).__name__, exc)
    except Exception as exc:  # noqa: BLE001
        print("capture crashed", type(exc).__name__, exc)

    # what _faces() alone says
    try:
        got = C._faces(shape, tolerant=True)
        print("_faces ok", len(got))
    except C.CAD_CANDIDATE_ERRORS as exc:
        print("_faces raised", type(exc).__name__, exc)
    except Exception as exc:  # noqa: BLE001
        print("_faces crashed", type(exc).__name__, exc)

    total = 0
    for f in faces:
        t = BRep_Tool.Triangulation_s(f, TopLoc_Location())
        total += t.NbTriangles() if t else 0
    print("triangulation triangles", total)


if __name__ == "__main__":
    main()
