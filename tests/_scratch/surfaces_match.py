"""Scratch: capture 的 count/签名 与导出 glb 的 count/签名 差在哪。

    python tests/_scratch/surfaces_match.py 11 <base.glb>
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))

STORE = HERE.parent / "runs/hull4/out/USSnathonjames01assem.glb.cad"


def main():
    want = int(sys.argv[1]) if len(sys.argv) > 1 else 11
    glb = Path(sys.argv[2]) if len(sys.argv) > 2 else None
    import math
    import numpy as np
    from OCP.BRep import BRep_Tool
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS
    from forgebridge.cad_source import read_definition, shape_roots
    from forgebridge import cad_cells as C
    from forgebridge.glb import Scene

    doc, label = read_definition(STORE / f"{want}.xbf")
    tool, roots = shape_roots(doc)
    shape = tool.GetShape_s(roots.Value(1))
    faces = []
    it = TopExp_Explorer(shape, TopAbs_FACE)
    while it.More():
        faces.append(TopoDS.Face_s(it.Current()))
        it.Next()
    BRepMesh_IncrementalMesh(shape, .1, False, math.radians(12.), False)

    points = []
    total = 0
    for f in faces:
        loc = TopLoc_Location()
        mesh = BRep_Tool.Triangulation_s(f, loc)
        total += mesh.NbTriangles()
        trsf = loc.Transformation()
        points.extend(mesh.Node(i).Transformed(trsf).Coord()
                      for i in range(1, mesh.NbNodes() + 1))
    pts = np.asarray(points, dtype=np.float64) * 0.001
    sig_capture = C._signature(pts)
    print("capture: tris", total, "nodes", len(pts), "sig", sig_capture.hex()[:16])
    print("  bounds m", pts.min(axis=0), pts.max(axis=0))

    if glb and glb.is_file():
        scene = Scene(str(glb))
        try:
            for i, node in enumerate(scene.data.get("nodes", [])):
                if "mesh" not in node:
                    continue
                mesh = scene.data["meshes"][node["mesh"]]
                for p in mesh["primitives"]:
                    idx = scene.data["accessors"][p["indices"]]["count"]
                    pos = scene.accessor(p["attributes"]["POSITION"])
                    print("glb node", i, "tris", idx // 3, "verts", len(pos),
                          "sig", C._signature(pos).hex()[:16])
                    print("  bounds m", pos.min(axis=0), pos.max(axis=0))
                    d = np.abs(np.sort(pos, axis=0) - np.sort(pts, axis=0))
                    if len(pos) == len(pts):
                        print("  same node count, max per-axis diff", d.max())
                    near = np.abs(pts[:len(pos)] - pos).max() if len(pos) <= len(pts) else None
                    print("  straight diff", near)
        finally:
            scene.close()


if __name__ == "__main__":
    main()
