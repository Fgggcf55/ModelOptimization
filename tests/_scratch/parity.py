"""Position parity (V2): do our vertices sit where MoI's do, on the same face?

    python tests/_scratch/parity.py [def] [angle] [face,face,...]

V0 counts triangles, V1 counts vertices and edges. V2 asks the question a viewer
actually asks: same shape, same place? For each face we take our mesh vertices
and MoI's polygon vertices (bound by ``moi_per_face.py``), pair them by nearest
neighbour, and measure the distance -- first in the raw frame, then after a
per-face rigid registration (Kabsch, iterated on the pairs).

Two numbers matter and they mean different things:

* the transform. Both meshes come out of the same STEP in the same frame, so a
  rotation or an offset here is a *binding* bug (a face paired with the wrong
  polygon, an axis flip), not a meshing difference. Report it, don't absorb it.
* the distance. That is V2: the charter asks for a per-face max of 0.05 mm --
  MoI's own float noise on a 9.5 m part.

The fit is a **single** Kabsch on mutually-nearest pairs, used only as a check:
if it wants to move the mesh, that is a finding (and its size is printed as
`disp`). It is never applied to the numbers. An earlier version iterated the fit
to convergence, which quietly slid face 12 by 3.5 mm while reporting rot 0.00 and
|t| 0.000 -- the last increment is not the accumulated transform. A measurement
that moves its own input is not a measurement.

Coverage is measured **both ways with a plain nearest neighbour** (many-to-one),
not one-to-one: V1 already says the two sides can have different vertex counts,
and a greedy one-to-one match silently truncates to the smaller set, which makes
a face with 8 of MoI's 20 vertices read as perfect. The count difference is V1's
finding; V2 only asks how far apart the shapes are.

Weld radius. MoI does not weld its export (charter §121.5): on face 18 the same
corner is emitted twice, 0.051 mm apart, which is already over the charter's
0.05 mm V2 bar. Comparing raw sets therefore fails a face that is geometrically
identical, so each side is also clustered at WELD and compared as locations.
Both numbers are printed; the raw one is the honest spread, the welded one is the
one the bar can be applied to.
"""
import json
import sys

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np
from pathlib import Path

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
WANT = ([int(x) for x in sys.argv[3].split(",")] if len(sys.argv) > 3
        else [12, 13, 14, 15, 17, 18, 19, 31])
THRESH = 0.05
WELD = float(sys.argv[4]) if len(sys.argv) > 4 and not sys.argv[4].startswith("-") else 0.05
VERBOSE = "-v" in sys.argv

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
extras = {}
counts, est = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, extras)
# Pass `extras` through: a side can carry explicit parameters (paving crossings,
# or `FB_EDGE_FOLLOW` mid-line columns), and a probe that drops them measures a
# grid the product does not build.
samples = {k: C._edge_samples(edges.FindKey(k), n, extras.get(k))
           for k, n in counts.items()}

# --- our mesh, per face ------------------------------------------------------
ours = {}
for i, (surf, bounds, rev, loops, sides) in enumerate(faces):
    if sides:
        p, t, n = C._grid_mesh(surf, bounds, rev, sides, samples)
    elif sides is None:
        p, t, n = C._trim_mesh(surf, bounds, rev, loops, samples)
    else:
        p, t, n = C._plane_mesh(surf, rev, loops, samples)[:3]
    p = np.asarray(p, float)
    # Unique to 1 nm: the exporter welds coincident points too (charter §121.5),
    # so both sides are compared as vertex sets, not as triangle corners.
    q = np.unique(np.round(p, 6), axis=0)
    ours[i + 1] = q

# --- MoI mesh, per face ------------------------------------------------------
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

moi = {}
for k in range(len(faces)):
    idx = np.where(owner == k)[0]
    if not len(idx):
        continue
    pts = np.concatenate([V[f] for f in (F[i] for i in idx)])
    moi[k + 1] = np.unique(np.round(pts, 6), axis=0)


def mutual(A, B):
    """Pairs where each is the other's nearest: the only honest basis for a fit."""
    d = np.linalg.norm(A[:, None, :] - B[None, :, :], axis=2)
    ia = d.argmin(1)
    ib = d.argmin(0)
    keep = [i for i in range(len(A)) if ib[ia[i]] == i]
    if len(keep) < 3:
        return np.arange(len(A)), ia, d[np.arange(len(A)), ia]
    keep = np.array(keep)
    return keep, ia[keep], d[keep, ia[keep]]


def kabsch(A, B):
    ca, cb = A.mean(0), B.mean(0)
    H = (A - ca).T @ (B - cb)
    U, S, Vt = np.linalg.svd(H)
    d = 1.0 if np.linalg.det(Vt.T @ U.T) > 0 else -1.0
    R = Vt.T @ np.diag([1.0, 1.0, d]) @ U.T
    return R, cb - R @ ca


def register(A, B):
    """One rigid fit on mutually-nearest pairs, used only as a frame check.

    It reports how far it *would* move A.  An earlier version iterated the fit to
    convergence and printed the last increment: on face 12 that reported
    rot 0.00 deg / |t| 0.000 mm while quietly sliding the mesh 3.5 mm (7.379 ->
    3.824).  A measurement that moves its own input is not a measurement, so the
    fit is never applied.
    """
    ia, ib, _ = mutual(A, B)
    R, t = kabsch(A[ia], B[ib])
    disp = np.linalg.norm((A @ R.T + t) - A, axis=1).max()
    ang = np.degrees(np.arccos(np.clip((np.trace(R) - 1) / 2, -1, 1)))
    return ang, np.linalg.norm(t), disp


def weld(P, tol):
    """Replace each cluster of coincident vertices by its centroid."""
    n = len(P)
    par = list(range(n))

    def find(x):
        while par[x] != x:
            par[x] = par[par[x]]
            x = par[x]
        return x

    for i in range(n):
        for j in np.where(np.linalg.norm(P - P[i], axis=1) <= tol)[0]:
            a, b = find(i), find(int(j))
            if a != b:
                par[a] = b
    groups = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    return np.array([P[g].mean(0) for g in groups.values()]), len(groups)


print("V2 threshold: per-face max <= %.2f mm;  weld %.2f mm" % (THRESH, WELD))
print("%4s %5s %5s %6s %7s %7s %7s %6s %7s %6s"
      % ("face", "ours", "moi", "welded", "raw max", "raw bwd", "wld max",
         "rot", "disp", "V2"))
rows = []
for k in WANT:
    if k not in ours or k not in moi:
        print("%4d %5s %5s  not bound" % (k, len(ours.get(k, [])), len(moi.get(k, []))))
        continue
    A, B = ours[k], moi[k]

    def cover(X, Y):
        return np.linalg.norm(X[:, None, :] - Y[None, :, :], axis=2).min(1)

    ang, tn, disp = register(A, B)
    raw = np.concatenate([cover(A, B), cover(B, A)])
    Aw, na = weld(A, WELD)
    Bw, nb = weld(B, WELD)
    d = cover(Aw, Bw)
    d2 = cover(Bw, Aw)
    worst = max(d.max(), d2.max())
    ok = "PASS" if worst <= THRESH else "FAIL"
    print("%4d %5d %5d %6d %7.3f %7.3f %7.3f %6.2f %7.3f %6s"
          % (k, len(A), len(B), na + nb, raw.max(), cover(B, A).max(),
             worst, ang, disp, ok))
    rows.append((k, len(A), len(B), na, nb, worst, ang, tn, disp,
                 d.max(), d2.max()))

    if VERBOSE:
        for j in np.argsort(-d)[:5]:
            print("      ours %s -> %.2f mm" % (np.array2string(Aw[j], precision=1), d[j]))
        for j in np.argsort(-d2)[:5]:
            print("      moi  %s -> %.2f mm" % (np.array2string(Bw[j], precision=1), d2[j]))

if rows:
    worst = max(r[5] for r in rows)
    print("\nworst of the %d faces: %.3f mm  (%s)"
          % (len(rows), worst, "PASS" if worst <= THRESH else "FAIL"))
    print("  frame check: rot <= %.3f deg, a fit would move a mesh by <= %.3f mm"
          % (max(r[6] for r in rows), max(r[8] for r in rows)))
    for k, na, nb, wa, wb, w, ang, tn, disp, fwd, bwd in rows:
        print("  face %2d  ours %3d->%3d / moi %3d->%3d welded  "
              "ours->moi %8.3f  moi->ours %8.3f  rot %5.2f  disp %6.3f"
              % (k, na, wa, nb, wb, fwd, bwd, ang, disp))
