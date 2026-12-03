"""Is MoI's in-face column pitch a constant 3D step, or a fixed count?

    python tests/_scratch/u_pitch.py [def] [face ...]

Section 127 measured face 23/27 as 11 equal-arc columns of 853.0 mm and section
128 guessed that the 11 comes from n = int(L/step + 1) with step about 853 mm --
which would mean the face driver carries a max edge 6.8x the curve driver's
125 mm.  That guess has one cheap falsifier: run it over faces of very different
size.

  * pitch stays about 853 mm on every face  -> a per-face step, n grows with L;
  * count stays 11 on every face            -> a fixed 11-way split of u, pitch
                                               scales with the span;
  * neither                                 -> the count comes from somewhere
                                               else (boundary nodes, trim).

For each face this prints the mid-line arc length, the number of interior u
lines, the modal coarse gap in u (units of the face's u span) and in mm.
"""
import sys
sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.gp import gp_Pnt

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
WANT = [int(x) for x in sys.argv[2:]] or [1, 2, 7, 8, 20, 23, 24, 25, 26, 27, 28]
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)

V, F = [], []
for line in open("D:/moi_capture/_oracle/hull4_moi.obj"):
    if line.startswith("v "):
        V.append([float(x) for x in line.split()[1:4]])
    elif line.startswith("f "):
        F.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
V = np.array(V)
# MoI's OBJ is Y-up: (x, y, z) -> (x, -z, y)
V = np.stack([V[:, 0], -V[:, 2], V[:, 1]], axis=1)
surfs = [f[0] for f in faces]


def geom(surf):
    from OCP.Geom import Geom_Plane
    from OCP.gp import gp_Pln
    if isinstance(surf, gp_Pln):
        return Geom_Plane(surf)
    lvl1 = surf.Surface()
    try:
        return lvl1.Surface()
    except AttributeError:
        return Geom_Plane(lvl1)


def uv(surf, p):
    pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(float(p[0]), float(p[1]), float(p[2])), geom(surf))
    if not pr.NbPoints():
        return None
    a, b = pr.LowerDistanceParameters()
    return float(a), float(b), float(pr.LowerDistance())


def cluster(vals, tol):
    out = []
    for x in sorted(vals):
        if out and x - out[-1][0] <= tol:
            c, n = out[-1]
            out[-1] = ((c * n + x) / (n + 1.0), n + 1)
        else:
            out.append((x, 1))
    return [c for c, _ in out]


print("face  polys  u span      v span     mid-len  n_u   modal_gap_u  modal_mm  all_gaps_mm")
for k in WANT:
    if k > len(faces):
        continue
    surf = surfs[k - 1]
    from OCP.gp import gp_Pln as _Pln
    if isinstance(surf, _Pln):
        print("%4d  plane, skipped" % k)
        continue
    mine = []
    for i, f in enumerate(F):
        ok = True
        for p in V[f]:
            r = uv(surf, p)
            if r is None or r[2] > 0.5:
                ok = False
                break
        if ok:
            mine.append(i)
    if not mine:
        print("%4d  none" % k)
        continue
    pts = []
    for i in mine:
        for vi in F[i]:
            r = uv(surf, V[vi])
            if r is not None:
                pts.append(r)
    pts = np.array(pts)
    u, v = pts[:, 0], pts[:, 1]
    u0, u1, v0, v1 = u.min(), u.max(), v.min(), v.max()
    vm = 0.5 * (v0 + v1)
    # mid-line arc length and the u-gaps it carries
    us = np.linspace(u0, u1, 257)
    xyz = np.array([list(surf.Value(float(a), float(vm)).Coord()) for a in us])
    step = np.linalg.norm(np.diff(xyz, axis=0), axis=1)
    arclen = float(step.sum())
    cum = np.concatenate([[0.0], np.cumsum(step)])

    uu = cluster(u, 1e-4)
    gaps = np.diff(uu)
    if len(gaps) == 0:
        print("%4d  %5d  %.4f-%.4f  %.2f        %.1f  --" % (k, len(mine), u0, u1, v1 - v0, arclen))
        continue
    vals, counts = np.unique(np.round(gaps, 4), return_counts=True)
    modal = float(vals[np.argmax(counts)])
    scale = arclen / max(u1 - u0, 1e-9)
    mm = gaps * scale
    mm = mm[mm > 1.0]
    coarse = mm[mm > 0.6 * mm.max()] if len(mm) else np.array([0.0])
    print("%4d  %5d  %.4f-%.4f  %.3f-%.3f  %8.1f  %3d  %10.5f  %8.1f  %s"
          % (k, len(mine), u0, u1, v0, v1, arclen, len(uu) - 1, modal,
             float(np.median(coarse)) if len(coarse) else 0.0,
             " ".join("%.0f" % x for x in np.sort(mm))))
