"""Is MoI's u value set exactly the dyadic refinement of an n-equal split?

    ./runtime/python.exe tests/_scratch/u_dyadic_fit.py [def] [face,face,...]

Section 153.5 says the base columns are the trimmed u range divided into n equal
steps, and 153.2(b) says SubdivideNode bisects at the parameter midpoint inside
a band (0x18049c508:160).  Both together imply that every u grid line MoI emits
sits at

    u = u0 + (u1 - u0) * (i + m / 2**k) / n

so the gap between two consecutive grid lines is  W * 2**-k  with W = 1/n.  Every
gap is therefore W times a power of two, which gives two independent, robust
checks that need no oracle and no triangle counts:

  1. gap/mingap must be a power of two for every gap (the 1,1,1,1,2,2,4,4,4,4
     sequence of section 153.6 is exactly this, with mingap = W/4),
  2. the largest gap must equal one whole band, so n = 1 / max(gap) in
     normalised units.

A third check then re-runs the arithmetic forward: with that n, is every value
within projection noise of (i + m/2**k)/n?

Only u values carried by two different polygons are used: MoI also puts extra
sample vertices on trim boundaries, at u values that are not grid lines, and
those would swamp the small gaps.

Prints per face: the gap sequence in units of the smallest gap, the implied n,
and the residual of the forward check in units of the u span.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np

from forgebridge import cad_cells as C, cad_source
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


def uv_of(surf, p):
    pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*[float(x) for x in p]), surf.Surface().Surface())
    if not pr.NbPoints():
        return None
    return pr.LowerDistanceParameters()


def fold(vals, tol):
    out = []
    for x in vals:
        if not out or x - out[-1] > tol:
            out.append(x)
        else:
            out[-1] = 0.5 * (out[-1] + x)
    return out


for n in WANT:
    surf, bounds, rev, loops, sides = faces[n - 1]
    idx = np.where(owner == n - 1)[0]
    print("=" * 76)
    print("face %d   MoI polygons %d" % (n, len(idx)))
    if not len(idx):
        continue
    usets = []
    for i in idx:
        us = sorted(set(round(uv[0], 7) for uv in
                       (uv_of(surf, V[j]) for j in F[i]) if uv is not None))
        if us:
            usets.append(us)
    from collections import Counter
    cnt = Counter(x for s in usets for x in s)
    raw = sorted(x for x, c in cnt.items() if c >= 2)
    if len(raw) < 3:
        print("  only %d shared u values, skip" % len(raw))
        continue
    # bounds is OCCT's (UMin, UMax, VMin, VMax).  The trimmed u domain is the
    # denominator the model divides, NOT the range of shared u values: the two
    # outer grid lines (i = 0 and i = n) belong to one polygon only and are
    # dropped by the >= 2 filter.
    u0, u1 = float(bounds[0]), float(bounds[1])
    span = u1 - u0
    # grid lines are further apart than the boundary sampling jitter; fold at
    # 0.5% of the span, which is well below any plausible band width (n <= 32)
    uu = fold(raw, 0.005 * span)
    print("  shared u %d -> grid lines %d   trimmed u [%.6f, %.6f] span %.6f"
          % (len(raw), len(uu), u0, u1, span))
    if len(uu) < 3:
        print("  folded to %d lines, skip" % len(uu))
        continue
    du = np.diff(uu) / span
    q = du.min()
    print("  gaps/span : %s" % " ".join("%.4f" % x for x in du))
    print("  gaps/q    : %s" % " ".join("%.2f" % (x / q) for x in du))

    # check 1: every gap is q times a power of two
    ratio = du / q
    lg = np.log2(ratio)
    dev = np.abs(lg - np.round(lg))
    worst = dev.max()
    n_est = 1.0 / du.max()
    print("  check1  gap/mingap power of two: worst %.3f in log2 (%.1f%% in value)"
          % (worst, 100.0 * (2 ** worst - 1)))
    print("  n implied by largest gap = 1/%.4f = %.2f" % (du.max(), n_est))

    # check 2: forward arithmetic with the integer n nearest the estimate
    nn = max(1, int(round(n_est)))
    t = (np.array(uu) - u0) / span
    best = None
    for cand in (nn - 1, nn, nn + 1):
        if cand < 1:
            continue
        f = t * cand
        r = np.abs(f - np.round(f))
        for k in range(1, 8):
            g = f * (2 ** k)
            r = np.minimum(r, np.abs(g - np.round(g)) / (2 ** k))
        if best is None or r.max() < best[0]:
            best = (float(r.max()), cand)
    print("  check2  forward fit at n=%d: worst residual %.2e band = %.2e x span"
          % (best[1], best[0], best[0] / best[1]))
    print("  -> %s" % ("PASS: band = trimmed span / %d, bands bisected at param midpoints"
                       % best[1] if best[0] < 2e-3 else
                       "FAIL: no n makes every value band-dyadic"))
