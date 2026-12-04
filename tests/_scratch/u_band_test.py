"""Is MoI's base column grid equal in parameter or equal in arc length?

    ./runtime/python.exe tests/_scratch/u_band_test.py [def] [face,face,...]

Section 129.3 concluded "equal arc, not equal param: j/n residual 29.6 mm vs
0.0 mm".  The uv corners of MoI's own polygons say otherwise on face 14: the
seven band boundaries come out 0.07260 / 0.07260 / 0.07258 / 0.07258 / 0.07255
/ 0.07253, i.e. equal in parameter to 0.1%.  Those two readings cannot both be
right, so this probe prints, per face:

  * the band boundaries (u values shared by exactly two polygons),
  * the parameter gap between them and its residual against a constant step,
  * the arc length of the v=vmid iso curve between them and that residual.

Whichever column is flat tells us which space MoI divides.  A surface that is
already arc-length parameterised makes both flat; then the probe says so and
the face cannot discriminate.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np

from forgebridge import cad_cells as C, cad_source
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.gp import gp_Pnt
from OCP.XCAFDoc import XCAFDoc_ShapeTool

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
WANT = [int(x) for x in (sys.argv[2] if len(sys.argv) > 2 else "14,23").split(",")]
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)

V, F = [], []
for line in open("D:/moi_capture/_oracle/hull4_moi.obj", encoding="utf-8", errors="ignore"):
    if line.startswith("v "):
        V.append([float(x) for x in line.split()[1:4]])
    elif line.startswith("f "):
        F.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
V = np.array(V)
V = np.stack([V[:, 0], -V[:, 2], V[:, 1]], axis=1)
owner = np.array(json.loads(Path("tests/_scratch/_out/moi_owner.json").read_text())["owner"])

N = 400  # samples along the iso curve


def uv_of(surf, p):
    pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*[float(x) for x in p]), surf.Surface().Surface())
    if not pr.NbPoints():
        return None
    return pr.LowerDistanceParameters()


def iso_len(surf, u0, u1, vmid):
    """Arc length of the v=vmid curve from u0..u1 (moi's u axis)."""
    ts = np.linspace(u0, u1, N + 1)
    pts = []
    for t in ts:
        p = surf.Value(t, vmid)
        pts.append([p.X(), p.Y(), p.Z()])
    pts = np.array(pts)
    return float(np.linalg.norm(np.diff(pts, axis=0), axis=1).sum())


for n in WANT:
    surf, bounds, rev, loops, sides = faces[n - 1]
    idx = np.where(owner == n - 1)[0]
    print("=" * 74)
    print("face %d   MoI polygons %d" % (n, len(idx)))
    if not len(idx):
        continue
    usets = []
    for i in idx:
        uvs = [uv_of(surf, V[j]) for j in F[i]]
        uvs = [uv for uv in uvs if uv is not None]
        if not uvs:
            continue
        usets.append(sorted(set(round(x[0], 6) for x in uvs)))
    # a band boundary is a u value carried by two different polygons
    from collections import Counter
    cnt = Counter(x for s in usets for x in s)
    raw = sorted(x for x, c in cnt.items() if c >= 2)
    # boundary sampling leaves near-duplicate u values (0.07153 / 0.07221 /
    # 0.07260 on face 14); fold anything closer than half a band into one node
    span = max(raw) - min(raw) if raw else 0.0
    tol = max(1e-9, 0.01 * (max(raw) - min(raw)) if raw else 1e-9)
    bnd = []
    for x in raw:
        if not bnd or x - bnd[-1] > tol:
            bnd.append(x)
        else:
            bnd[-1] = 0.5 * (bnd[-1] + x)
    if len(bnd) < 3:
        print("  too few shared u values (%d) to fit a grid" % len(bnd))
        continue
    print("  raw shared u %d -> bands %d (MoI polygons %d)" % (len(raw), len(bnd), len(idx)))
    print("  band boundaries (%d): %s" % (len(bnd), " ".join("%.5f" % x for x in bnd)))
    du = np.diff(bnd)
    vlo, vhi = bounds[1], bounds[3]
    vmid = 0.5 * (vlo + vhi)
    da = np.array([iso_len(surf, bnd[k], bnd[k + 1], vmid) for k in range(len(bnd) - 1)])
    for lab, d in (("param gap", du), ("arc gap  ", da)):
        mean = d.mean()
        res = np.abs(d - mean).max()
        print("  %s: min %.5f max %.5f mean %.5f   max|d-mean| %.5f (%.3f%% of mean)"
              % (lab, d.min(), d.max(), mean, res, 100.0 * res / mean))
    print("  param gaps: %s" % " ".join("%.5f" % x for x in du))
    print("  arc   gaps: %s" % " ".join("%.3f" % x for x in da))
    print("  -> ratio arc/param spread %.4f   (1.0 = surface is arc-parameterised)"
          % (da.std() / da.mean() / max(1e-12, du.std() / du.mean())))
