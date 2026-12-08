"""T24 - a strip may not span a face in one cell when that cell sags past the angle.

`_strip_mesh` runs the whole non-row direction of a face through a single cell
(three iso sides plus one trim end).  On hull4's strip faces the band is a few
millimetres wide and sags 0.000-0.081 mm across it; on the fixture's quarter
cylinder the same reading takes the 90-degree arc as that one cell and spans it
with a 70 mm triangle sagging 14.645 mm through the solid.

The guard is `_strip_fits`: the sag across the span may not exceed the trim sag
floor at this angle, nor the sag a chord is allowed when it turns by that angle.
These checks pin both sides of it, and then pin the fixture itself: with the
strip switch on, that model must come out exactly as it does with the switch off.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "app"))

import fblib as fb                          # noqa: E402

TRIANGLE_COUNT = """
import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app")
import base64, io, zlib
import numpy as np
from OCP.BRep import BRep_Tool
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BinTools import BinTools, BinTools_FormatVersion_CURRENT
from OCP.STEPControl import STEPControl_Reader
from OCP.TopAbs import TopAbs_FACE
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS
from forgebridge import cad_cells as C

reader = STEPControl_Reader()
reader.ReadFile("tests/fixtures/quarter_cyl.step")
reader.TransferRoots()
shape = reader.OneShape()
faces, edges = C._faces(shape, tolerant=True)
BRepMesh_IncrementalMesh(shape, 0.2, False, 0.5, True)
points, tris = [], []
for raw in C._children(shape, TopAbs_FACE, TopoDS.Face_s):
    loc = TopLoc_Location()
    mesh = BRep_Tool.Triangulation_s(raw, loc)
    base = len(points)
    trsf = loc.Transformation()
    points.extend(mesh.Node(i).Transformed(trsf).Coord() for i in range(1, mesh.NbNodes() + 1))
    for i in range(1, mesh.NbTriangles() + 1):
        a, b, c = mesh.Triangle(i).Get()
        tris.append([base + a - 1, base + b - 1, base + c - 1])
stream = io.BytesIO()
BinTools.Write_s(shape, stream, False, False, BinTools_FormatVersion_CURRENT)
encoded = base64.b64encode(zlib.compress(stream.getvalue())).decode("ascii")
result = C.tessellate(encoded, np.asarray(points, float), np.asarray(tris, np.int64),
                      1.0, (12.0, 0.0, 35.0))
tri = np.asarray(result[1])
pos = np.asarray(result[0], float) * 1000.0
A = pos[tri]
longest = float(np.linalg.norm(A[:, 1] - A[:, 0], axis=1).max())
runs = result[3].get("cad_runs", [])
print("RESULT " + __import__("json").dumps(
    {"triangles": int(len(tri)), "longest_edge": round(longest, 3),
     "strips": sum(1 for run in runs if run[0] == "strip")}))
"""


def tessellate(flag):
    out = fb.run_py(["-c", TRIANGLE_COUNT],
                    cwd=fb.APP,
                    # The band paving has rows of its own and is a different feature;
                    # this check is about the strip, so it stays off here.
                    env_extra={"FB_STRIP_TRIM": flag, "FB_SKIP_CONNECTIVITY": "1",
                               "FB_TRIM_BAND": "0"})
    for line in out["stdout"].splitlines():
        if line.startswith("RESULT "):
            return json.loads(line[len("RESULT "):])
    return None


def main():
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCP.gp import gp_Ax3, gp_Cylinder, gp_Dir, gp_Pnt

    from forgebridge import cad_cells as C

    S = fb.Suite("t24", "条带不得把弯曲面一格里跨过去")

    classes = {"a": 0, "b": 2, "c": 1}          # three iso sides, the v = high end is trim
    surface = gp_Cylinder(gp_Ax3(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), 50.0)

    narrow = BRepBuilderAPI_MakeFace(surface, 0.0, math.radians(5.0), 0.0, 100.0).Face()
    S.check("guard.accepts_narrow_band",
            C._strip_fits(BRepAdaptor_Surface(narrow), (0.0, math.radians(5.0), 0.0, 100.0),
                          classes, 12.0),
            "a 5-degree band sags 0.048 mm across its span")

    wide = BRepBuilderAPI_MakeFace(surface, 0.0, math.pi / 2.0, 0.0, 100.0).Face()
    S.check("guard.rejects_quarter_arc",
            not C._strip_fits(BRepAdaptor_Surface(wide),
                              (0.0, math.pi / 2.0, 0.0, 100.0), classes, 12.0),
            "the 90-degree arc sags 14.645 mm across its span")

    off = tessellate("0")
    on = tessellate("1")
    S.check("fixture.off_result", bool(off), off)
    S.check("fixture.on_result", bool(on), on)
    if off and on:
        S.eq("fixture.strip_takes_no_face", on["strips"], 0)
        S.eq("fixture.same_triangles_as_off", on["triangles"], off["triangles"])
        S.check("fixture.no_long_spanning_triangle",
                on["longest_edge"] <= off["longest_edge"] + 1e-6,
                (round(on["longest_edge"], 2), round(off["longest_edge"], 2)))
        S.note("fixture", {"off": off, "on": on})
    return S.finish()


if __name__ == "__main__":
    fb.main_guard(main)
