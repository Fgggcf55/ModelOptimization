"""Is MoI's grid equal-length in arc, and if so at what base width?

    python tests/_scratch/arc_table.py [def] [face ...]

Sections 162.3 and 164.4 left one question open: MoI's u table on face 23 reads
0.0233 x4 then 0.0905 x7, a ratio of 3.88 where 4 was expected, and its root
midpoint 0.5 appears at 0.4577.  Two explanations fit that:

  (a) the base grid is N equal *parameter* widths and the deviation is the
      importer's reparametrisation (162.3), or
  (b) the base grid is N equal *arc lengths*, and 3.88 is the honest ratio.

Parameter space cannot tell them apart, because a reparametrisation is allowed
to do exactly this.  Arc length can: it is geometry, not parametrisation.  So
re-express every boundary in accumulated arc length along the mid-isoline and
ask whether those values are dyadic.  If they are, the base grid is equal
length and N is readable; if not, no dyadic tree explains MoI and FB_PAVE should
stop being planned on that assumption.

Reported per face:
  - boundary count, arc length table, spacing in mm
  - for N in 8..48 and depth 0..5, the worst deviation from k / 2**j / N
  - the same test on the raw u table, for contrast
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
WANT = [int(x) for x in sys.argv[2:]] or [23, 26, 22]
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

N_SAMP = 8000


def uv_of(surf, p):
    pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*[float(x) for x in p]), surf.Surface().Surface())
    return pr.LowerDistanceParameters() if pr.NbPoints() else None


def real_corners(P, tol=5.0):
    """Drop collinear corners: a neighbour's union point, not this cell's (160.3)."""
    m = len(P)
    keep = []
    for k in range(m):
        a, b, c = P[(k - 1) % m], P[k], P[(k + 1) % m]
        e0, e1 = a - b, c - b
        n0, n1 = np.linalg.norm(e0), np.linalg.norm(e1)
        if n0 < 1e-9 or n1 < 1e-9:
            continue
        ang = np.degrees(np.arccos(np.clip(e0.dot(e1) / (n0 * n1), -1.0, 1.0)))
        if abs(180.0 - ang) >= tol:
            keep.append(P[k])
    return np.array(keep) if keep else np.zeros((0, 3))


def dedupe(x, tol=1e-4):
    x = np.sort(np.asarray(x, float))
    x = x[np.isfinite(x)]
    if not len(x):
        return x
    keep = [x[0]]
    for q in x[1:]:
        if q - keep[-1] > tol:
            keep.append(q)
    return np.array(keep)


def dyadic_error(vals, N, depth=5):
    """Worst distance from each value to the dyadic set k / 2**j / N, j <= depth."""
    cand = set()
    for j in range(0, depth + 1):
        for k in range(0, N * (2 ** j) + 1):
            cand.add(k / float(N * (2 ** j)))
    cand = np.array(sorted(cand))
    return np.abs(vals[:, None] - cand[None, :]).min(1)


for n in WANT:
    surf = faces[n - 1][0]
    bb = surf.Surface().Surface().Bounds()
    u0, u1, v0, v1 = bb[0], bb[1], bb[2], bb[3]
    vv = 0.5 * (v0 + v1)
    us = np.linspace(u0, u1, N_SAMP + 1)
    P = np.array([[surf.Value(float(u), float(vv)).X(), surf.Value(float(u), float(vv)).Y(),
                   surf.Value(float(u), float(vv)).Z()] for u in us])
    L = np.linalg.norm(np.diff(P, axis=0), axis=1)
    cum = np.concatenate([[0.0], np.cumsum(L)])          # arc length from u0
    total = cum[-1]

    idx = np.where(owner == n - 1)[0]
    pts = [real_corners(V[F[i]]) for i in idx]
    pts = np.vstack([q for q in pts if len(q)])
    uvs = [x for x in (uv_of(surf, p) for p in pts) if x is not None]
    uu = dedupe([x[0] for x in uvs])
    vv_tab = dedupe([x[1] for x in uvs])

    # arc coordinates of those u values
    ss = np.interp(uu, us, cum) / total

    print("=" * 78)
    print("face %d   %d corners after dropping collinear,  u table %d,  v table %d"
          % (n, len(pts), len(uu), len(vv_tab)))
    print("  arc length along the mid-isoline: %.1f mm" % total)
    print("  u   : " + " ".join("%.4f" % x for x in uu))
    print("  s   : " + " ".join("%.4f" % x for x in ss))
    print("  mm  : " + " ".join("%.1f" % (x * total) for x in ss))
    print("  ds  : " + " ".join("%.4f" % x for x in np.diff(ss)))

    best = None
    for N in range(8, 49):
        e = dyadic_error(ss, N, 5)
        if best is None or e.max() < best[1]:
            best = (N, e.max(), e.mean())
    print("  dyadic on s : best N=%d  max dev %.5f  mean %.5f" % best)
    for N in (8, 11, 12, 16, 22, 24, 32, 44):
        e = dyadic_error(ss, N, 5)
        print("      N=%2d  max %.5f  mean %.5f  over 0.004: %d/%d"
              % (N, e.max(), e.mean(), int((e > 0.004).sum()), len(e)))
    e = dyadic_error(uu, 44, 5)
    print("  dyadic on u (N=44) : max %.5f  mean %.5f" % (e.max(), e.mean()))
