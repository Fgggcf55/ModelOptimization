"""How MoI arranges its polygons on face 23: uv boxes of every polygon."""
import json, sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app"); sys.path.insert(0, "tests/_scratch")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.gp import gp_Pnt

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
FI = int(sys.argv[2]) if len(sys.argv) > 2 else 23
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
surf, bounds, rev, loops, sides = faces[FI - 1]
surface = surf.Surface().Surface()

V, F = [], []
for line in open("D:/moi_capture/_oracle/hull4_moi.obj", encoding="utf-8", errors="ignore"):
    if line.startswith("v "):
        V.append([float(x) for x in line.split()[1:4]])
    elif line.startswith("f "):
        F.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
V = np.array(V)
V = np.stack([V[:, 0], -V[:, 2], V[:, 1]], axis=1)
owner = np.array(json.loads(Path("tests/_scratch/_out/moi_owner.json").read_text())["owner"])

rows = []
for i, f in enumerate(F):
    if owner[i] != FI - 1:
        continue
    pts = V[f]
    uv = np.array([GeomAPI_ProjectPointOnSurf(gp_Pnt(*map(float, p)), surface)
                   .LowerDistanceParameters() for p in pts])
    rows.append((len(f), uv[:, 0].min(), uv[:, 0].max(), uv[:, 1].min(), uv[:, 1].max()))
rows.sort()
print("face %d: %d polygons" % (FI, len(rows)))
print(" nv    u0     u1     du     v0     v1     dv")
for nv, u0, u1, v0, v1 in rows:
    print("%3d %6.3f %6.3f %6.3f %6.3f %6.3f %6.3f" % (nv, u0, u1, u1 - u0, v0, v1, v1 - v0))
