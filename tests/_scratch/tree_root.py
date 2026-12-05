"""Does MoI's cell layout grow from ONE root over the whole UV domain?

    python tests/_scratch/tree_root.py [def] [face ...]

Round 46 proved every interior boundary is the midpoint of two others, and round
46's section 162.5 concluded from "0.5 is not in face 23's boundary table" that a
coarse grid must exist before the first cut.  That inference is wrong on its own
terms: 0.5 is the natural domain's midpoint, not our UV's, and an interior split
is never a leaf.

This probe tests the root directly.  Starting from the full boundary range it
recurses: an interval with no boundary strictly inside is a leaf; otherwise the
midpoint of the interval must itself be a boundary, and both halves are checked
in turn.  The first interval that violates this is where the single tree ends --
that is the coarse grid, if there is one.

Also prints the dyadic depth test (f * 2^d integral) as a second opinion.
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


def uv_of(n):
    surf = faces[n - 1][0]
    idx = np.nonzero(owner == n - 1)[0]
    pts = V[np.unique(np.concatenate([F[i] for i in idx]))]
    uv = []
    for p in pts:
        pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*[float(x) for x in p]), surf.Surface().Surface())
        uv.append(pr.LowerDistanceParameters() if pr.NbPoints() else (np.nan, np.nan))
    return np.array(uv)


def check(b, tol):
    """Recurse the midpoint tree over [b[0], b[-1]]; return (bad intervals, depth)."""
    bad = []
    depth = [0]

    def rec(lo, hi, d):
        depth[0] = max(depth[0], d)
        inner = b[(b > lo + tol) & (b < hi - tol)]
        if len(inner) == 0:
            return
        mid = 0.5 * (lo + hi)
        j = int(np.argmin(np.abs(b - mid)))
        if abs(b[j] - mid) > tol:
            bad.append((lo, hi, mid, b[j]))
            return
        rec(lo, b[j], d + 1)
        rec(b[j], hi, d + 1)

    rec(b[0], b[-1], 0)
    return bad, depth[0]


for n in WANT:
    uv = uv_of(n)
    print("=" * 72)
    for axis in (0, 1):
        b = np.unique(uv[:, axis])
        if len(b) < 3:
            print("face %d %s: only %d values" % (n, "uv"[axis], len(b)))
            continue
        span = b[-1] - b[0]
        out = []
        for tol in (5e-4, 2e-3, 1e-2):
            bad, dep = check(b, tol * span)
            out.append("tol %.0e: %d bad, depth %d" % (tol, len(bad), dep))
        print("face %2d %s: %3d boundaries  %s" % (n, "uv"[axis], len(b), " | ".join(out)))
        bad, dep = check(b, 2e-3 * span)
        for lo, hi, mid, got in bad[:4]:
            print("     breaks in (%.4f, %.4f): midpoint %.4f, nearest %.4f (off %.4f)"
                  % (lo, hi, mid, got, got - mid))
        f = (b - b[0]) / span
        line = []
        for d in range(4, 15):
            q = f * (2 ** d)
            line.append("%d:%.1f" % (d, np.abs(q - np.round(q)).max()))
        print("     dyadic depth  " + "  ".join(line[::2]))
