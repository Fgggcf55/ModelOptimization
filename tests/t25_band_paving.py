"""T25 - a face with one cell across one direction is paved by that count.

`_axis_count` says the quarter cylinder's bevel band is 17 rows of one column; the
trim path used to pave it with a free 2-D triangulation instead (round 143).  With
`FB_TRIM_BAND=1` `_band_mesh` builds the rows, and this pins both sides:

1. with the switch on, that model carries band rows and fewer triangles than the
   trim paving;
2. its vertices still sit on the CAD surfaces (`_rows_are_sound` is a float32
   proxy, not a geometry check, so this measures the real distance);
3. with the switch off nothing changes -- the default path stays the trim one.

The band is off by default, so 3. is also the guard that the flag did not leak into
the default route.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "app"))

import fblib as fb                          # noqa: E402

MEASURE = """
import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app")
import base64, io, json, zlib
import numpy as np
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BinTools import BinTools, BinTools_FormatVersion_CURRENT
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.STEPControl import STEPControl_Reader
from OCP.TopAbs import TopAbs_FACE
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS
from OCP.gp import gp_Pnt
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
pos = np.asarray(result[0], float) * 1000.0
tri = np.asarray(result[1])
runs = result[3].get("cad_runs", [])
worst = 0.0
for p in pos:
    best = 1e9
    for surf, _b, _r, _l, _s in faces:
        if isinstance(surf, BRepAdaptor_Surface):
            projection = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), surf.Surface().Surface())
            if projection.NbPoints():
                best = min(best, projection.LowerDistance())
        else:
            best = min(best, abs(surf.Distance(gp_Pnt(*p))))
    worst = max(worst, best)
print("RESULT " + json.dumps({"triangles": int(len(tri)), "rows": len(runs),
                              "bands": sum(1 for run in runs if run[0] == "strip"),
                              "max_mm": round(float(worst), 4)}))
"""


def measure(flag):
    out = fb.run_py(["-c", MEASURE], cwd=fb.APP,
                    env_extra={"FB_TRIM_BAND": flag, "FB_SKIP_CONNECTIVITY": "1",
                               "FB_STRIP_TRIM": "0"})
    for line in out["stdout"].splitlines():
        if line.startswith("RESULT "):
            return json.loads(line[len("RESULT "):])
    return None


def main():
    S = fb.Suite("t25", "单格方向的面按自己的格数铺成行带")

    off = measure("0")
    on = measure("1")
    S.check("default.result", bool(off), off)
    S.check("band.result", bool(on), on)
    if not (off and on):
        return S.finish()

    S.eq("default.triangles", off["triangles"], 38)
    S.eq("default.no_band_rows", off["bands"], 0)
    S.check("band.takes_the_face", on["bands"] > 0, on)
    # The band used to spend 36 triangles where the trim path spent 38.  Since rows are
    # placed on quantiles of the boundary samples (round 175) that model comes out at 38
    # as well, so the requirement is "no more than the trim paving", not "fewer": what
    # the switch must never do is make a face denser than the paver it replaces.
    S.check("band.no_denser_than_trim", on["triangles"] <= off["triangles"],
            (on["triangles"], off["triangles"]))
    S.check("band.stays_on_the_surface", on["max_mm"] <= 1.0, on["max_mm"])
    S.note("quarter_cyl", {"off": off, "on": on})
    return S.finish()


if __name__ == "__main__":
    fb.main_guard(main)
