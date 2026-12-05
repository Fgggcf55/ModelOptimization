"""Is MoI's cell layout a binary midpoint tree?  (checks the oracle, not the code)

    python tests/_scratch/midpoint_tree.py [def] [face ...]

SubdivideNode (0x18049c508) splits a node at (lo+hi)/2 and then snaps to a knot
within span/10000.  If that is the whole story, every interior cell boundary on
a face must be the midpoint of two other boundaries (or of a boundary and the
domain end).  This probe tests that directly on the oracle's own u values: for
each boundary it looks for a pair whose midpoint reproduces it, and prints the
residual.  A layout that fails the test cannot come from midpoint bisection,
whatever the code says.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.gp import gp_Pnt

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
WANT = [int(x) for x in sys.argv[2:]] or [23, 24, 26]
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
owner = np.array(json.loads(Path("tests/_scratch/_out/moi_owner.json").read_text())["owner"])

V, F = [], []
for line in open("D:/moi_capture/_oracle/hull4_moi.obj", encoding="utf-8", errors="ignore"):
    if line.startswith("v "):
        V.append([float(x) for x in line.split()[1:4]])
    elif line.startswith("f "):
        F.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
V = np.array(V)
V = np.stack([V[:, 0], -V[:, 2], V[:, 1]], axis=1)

for n in WANT:
    surf = faces[n - 1][0]
    idx = np.nonzero(owner == n - 1)[0]
    pts = V[np.unique(np.concatenate([F[i] for i in idx]))]
    uv = []
    for p in pts:
        pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*[float(x) for x in p]), surf.Surface().Surface())
        uv.append(pr.LowerDistanceParameters() if pr.NbPoints() else (np.nan, np.nan))
    uv = np.array(uv)
    print("=" * 70)
    for axis in (0, 1):
        b = np.unique(np.round(uv[:, axis], 4))
        if len(b) < 3:
            print("face %d %s: only %d values, not a layout" % (n, "uv"[axis], len(b)))
            continue
        res = []
        for i in range(1, len(b) - 1):
            lo = b[:i]
            hi = b[i + 1:]
            mid = (lo[:, None] + hi[None, :]) / 2.0
            j = np.unravel_index(np.argmin(np.abs(mid - b[i])), mid.shape)
            res.append(abs(mid[j] - b[i]))
        res = np.array(res)
        print("face %2d %s: %2d boundaries, each is a midpoint of two others  "
              "median %.5f  p90 %.5f  max %.5f  %s"
              % (n, "uv"[axis], len(b), np.median(res), np.percentile(res, 90), res.max(),
                 "TREE" if res.max() < 2e-3 else "not a bisection tree"))
