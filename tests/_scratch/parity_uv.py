"""Where does a V2 difference come from: a shifted column, or a point off the surface?

    python tests/_scratch/parity_uv.py [def] [angle] [face]

`parity.py` says how far apart the two vertex sets are.  This says *why*: it
projects every vertex of both meshes onto the CAD surface, reads back its (u, v)
parameters and the distance to the surface, then prints the sorted parameter
values along each axis.

Two very different causes read the same in a distance:

* the columns sit at different parameters (a rule difference -- MoI divides the
  parameter domain where we divide arc length, or the reference iso curve is not
  the same one), in which case the u (or v) values interleave with a systematic
  drift and the surface gaps stay at zero;
* one side is off the surface (a sampling bug), in which case the gaps are non
  zero and the parameters agree.

Nothing here changes the product; it only splits the number.
"""
import json
import sys

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np
from pathlib import Path

from forgebridge import cad_cells as C, cad_source
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.gp import gp_Pnt

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
FACE = int(sys.argv[3]) if len(sys.argv) > 3 else 12

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, {})
samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}

surf, bounds, rev, loops, sides = faces[FACE - 1]
if sides:
    p, t, n = C._grid_mesh(surf, bounds, rev, sides, samples)
elif sides is None:
    p, t, n = C._trim_mesh(surf, bounds, rev, loops, samples)
else:
    p, t, n = C._plane_mesh(surf, rev, loops, samples)[:3]
A = np.unique(np.round(np.asarray(p, float), 6), axis=0)

V, F = [], []
for line in open("D:/moi_capture/_oracle/hull4_moi.obj", encoding="utf-8", errors="ignore"):
    if line.startswith("v "):
        V.append([float(x) for x in line.split()[1:4]])
    elif line.startswith("f "):
        F.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
V = np.array(V)
V = np.stack([V[:, 0], -V[:, 2], V[:, 1]], axis=1)
owner = np.array(json.loads(
    Path("tests/_scratch/_out/moi_owner.json").read_text())["owner"])
idx = np.where(owner == FACE - 1)[0]
B = np.unique(np.round(np.concatenate([V[f] for f in (F[i] for i in idx)]), 6), axis=0)

geom = surf.Surface().Surface()

def uv(P):
    U, Vv, D = [], [], []
    for q in P:
        pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*q), geom)
        if not pr.NbPoints():
            raise SystemExit("no projection for %s" % q)
        u, v = pr.LowerDistanceParameters()
        U.append(u)
        Vv.append(v)
        D.append(pr.LowerDistance())
    return np.array(U), np.array(Vv), np.array(D)

ua, va, da = uv(A)
ub, vb, db = uv(B)
print("face %d  bounds u %.6f..%.6f  v %.6f..%.6f  grid %s"
      % (FACE, bounds[0], bounds[1], bounds[2], bounds[3],
         ("%dx%d" % (sides[2]["cells"], sides[0]["cells"])) if sides else
         ("trim" if sides is None else "plane")))
print("  ours %d vertices  off-surface max %.6f mm" % (len(A), da.max()))
print("  moi  %d vertices  off-surface max %.6f mm" % (len(B), db.max()))

def clusters(x, tol):
    x = np.sort(x)
    out = [[x[0]]]
    for t in x[1:]:
        if t - out[-1][-1] <= tol:
            out[-1].append(t)
        else:
            out.append([t])
    return [float(np.mean(c)) for c in out]

print("\n  ours u (clustered, 1e-6):")
print("    " + " ".join("%.6f" % t for t in clusters(ua, 1e-6)))
print("  moi  u (clustered, 1e-6):")
print("    " + " ".join("%.6f" % t for t in clusters(ub, 1e-6)))
print("  ours v (clustered, 1e-6):")
print("    " + " ".join("%.6f" % t for t in clusters(va, 1e-6)))
print("  moi  v (clustered, 1e-6):")
print("    " + " ".join("%.6f" % t for t in clusters(vb, 1e-6)))

print("\n  ours u range %.6f  moi u range %.6f" % (np.ptp(ua), np.ptp(ub)))
uc_a = np.array(clusters(ua, 1e-6))
uc_b = np.array(clusters(ub, 1e-6))
if len(uc_a) == len(uc_b):
    frac_a = (uc_a - uc_a[0]) / np.ptp(uc_a)
    frac_b = (uc_b - uc_b[0]) / np.ptp(uc_b)
    print("  u as fractions: ours %s" % np.array2string(frac_a, precision=4))
    print("                  moi  %s" % np.array2string(frac_b, precision=4))
    print("  max |frac diff| %.4f  (x span %.1f mm = %.2f mm)"
          % (np.abs(frac_a - frac_b).max(),
             np.linalg.norm(np.array([np.ptp(A[:, i]) for i in range(3)])),
             np.abs(frac_a - frac_b).max() *
             np.linalg.norm(np.array([np.ptp(A[:, i]) for i in range(3)]))))
