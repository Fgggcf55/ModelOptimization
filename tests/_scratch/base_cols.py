"""Where does the BASE column count come from?  (round 17, section 133)

    python tests/_scratch/base_cols.py [def] [face ...]

Section 132 left one number unexplained: the base column count is 8/8/8/8/11/7 for
faces 12/17, 22/30, 21/29, 26/28, 23/27, 15/31.  It is not a step (`L/125`), not a
power of two, not the turning angle, and not the surface's knot spans.

This probe measures both directions of each face from the MoI polygons themselves
(trimmed u/v extents per polygon, deduped into grid lines), converts them to mm
along mid-lines, and prints:

  cols / rows        how many MoI cells in each direction
  widths             mm per cell, so halvings are visible
  base               the widest (unsplit) width and how many of them fit
  param              the grid lines as a fraction of the TRIMMED range and of the
                     surface's own knot range -- equal-param vs equal-arc
  rules              the candidate counts: int(L/125+1), ceil(L/125), L_u/w_base
"""
import sys
sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.gp import gp_Pnt, gp_Pln

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
WANT = [int(x) for x in sys.argv[2:]] or [12, 15, 17, 21, 22, 23, 26, 27, 28, 29, 30, 31]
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
V = np.stack([V[:, 0], -V[:, 2], V[:, 1]], axis=1)   # MoI OBJ is Y-up


def geom(surf):
    if isinstance(surf, gp_Pln):
        from OCP.Geom import Geom_Plane
        return Geom_Plane(surf)
    lvl1 = surf.Surface()
    try:
        return lvl1.Surface()
    except AttributeError:
        return Geom_Plane(lvl1)


def dedupe(xs, rel=2e-4):
    xs = np.array(sorted(xs))
    keep = [xs[0]]
    for x in xs[1:]:
        if x - keep[-1] > rel * max(1.0, abs(x)):
            keep.append(x)
    return np.array(keep)


def walk(surf, fixed, lo, hi, along_u, n=6001):
    us = np.linspace(lo, hi, n)
    pts = np.array([[float(c) for c in
                     (surf.Value(float(a), fixed) if along_u else surf.Value(fixed, float(a))).Coord()]
                    for a in us])
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    return us, cum


def widths(bounds, us, cum):
    out = []
    for a, b in zip(bounds[:-1], bounds[1:]):
        i = int(np.searchsorted(us, a))
        j = min(int(np.searchsorted(us, b)), len(us) - 1)
        out.append(float(cum[j] - cum[i]))
    return out


def base_of(ws):
    ws = np.array(ws)
    if not len(ws):
        return 0.0, 0
    w = float(np.median(ws[ws >= 0.8 * ws.max()]))
    return w, int(round(ws.sum() / w)) if w > 0 else 0


print("%4s %5s %5s %5s %7s %7s %8s %8s" %
      ("face", "polys", "u_ln", "v_ln", "u_mm", "v_mm", "area_m2", "cell_mm2"))

for k in WANT:
    if k > len(faces):
        continue
    surf = faces[k - 1][0]
    G = geom(surf)

    def uv(p):
        pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(float(p[0]), float(p[1]), float(p[2])), G)
        if not pr.NbPoints():
            return None
        a, b = pr.LowerDistanceParameters()
        return float(a), float(b), float(pr.LowerDistance())

    mine = []
    for i, f in enumerate(F):
        ok = True
        for p in V[f]:
            r = uv(p)
            if r is None or r[2] > 0.5:
                ok = False
                break
        if ok:
            mine.append(f)
    if len(mine) < 2:
        print("%4d  %d polys -- too few" % (k, len(mine)))
        continue

    ub, vb = [], []
    for f in mine:
        pts = [uv(V[q]) for q in f]
        us = [p[0] for p in pts]
        vs = [p[1] for p in pts]
        ub += [min(us), max(us)]
        vb += [min(vs), max(vs)]
    ub, vb = dedupe(ub), dedupe(vb)
    u0, u1, v0, v1 = float(ub[0]), float(ub[-1]), float(vb[0]), float(vb[-1])

    uus, ucum = walk(surf, 0.5 * (v0 + v1), u0, u1, True)
    vvs, vcum = walk(surf, 0.5 * (u0 + u1), v0, v1, False)
    cw = widths(ub, uus, ucum)
    rw = widths(vb, vvs, vcum)
    Lu, Lv = float(ucum[-1]), float(vcum[-1])

    area = 0.0
    for f in mine:
        p = V[f]
        for t in range(1, len(p) - 1):
            area += 0.5 * float(np.linalg.norm(np.cross(p[t] - p[0], p[t + 1] - p[0])))

    cb, cn = base_of(cw)
    rb, rn = base_of(rw)
    print("%4d %5d %5d %5d %7.1f %7.1f %8.3f %8.1f"
          % (k, len(mine), len(cw), len(rw), Lu, Lv, area * 1e-6, area / max(len(mine), 1)))
    print("     cols mm  %s" % " ".join("%.0f" % x for x in cw))
    print("     rows mm  %s" % " ".join("%.0f" % x for x in rw))
    print("     base     %d x %.1f mm (u)   %d x %.1f mm (v)"
          % (cn, cb, rn, rb))
    print("     rules    int(L/125+1)=%d  ceil(L/125)=%d  L_u/w_base=%.2f  "
          "L_u/L_v=%.2f"
          % (int(Lu / 125.0 + 1), int(np.ceil(Lu / 125.0)), Lu / max(cb, 1e-9), Lu / max(Lv, 1e-9)))

    pu = [(x - u0) / max(u1 - u0, 1e-12) for x in ub]
    print("     u frac(trim) %s" % " ".join("%.3f" % x for x in pu))
    try:
        bs = surf.BSpline()
        uk = list(bs.UKnots())
        ud = bs.UDegree()
        a0, a1 = float(uk[ud]), float(uk[-ud - 1])
        print("     u frac(surf) %s   range %.4f..%.4f"
              % (" ".join("%.3f" % ((x - a0) / max(a1 - a0, 1e-12)) for x in ub), a0, a1))
    except Exception as exc:
        print("     (no u range: %s)" % type(exc).__name__)
