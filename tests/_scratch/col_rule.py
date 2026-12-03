"""Is MoI's base column split equal-arc or equal-angle?  (round 15, section 132)

    python tests/_scratch/col_rule.py [def] [face ...]

Section 129 fitted face 23's 11 base columns to "equal arc, n per face" with 0.0 mm
residual and section 131.5 noticed every column carries 5.38 deg, concluding the
column count follows the turning angle.  Both fits are indistinguishable on 23/26
because their curvature is nearly uniform.  This probe separates them on faces that
bend unevenly: for each face it takes the MoI polygons' u bounds as the column
boundaries, then walks the mid-line (v = centre) and attributes arc length and
turning angle to each column.

  * columns carry equal arc, unequal angle  -> equal-arc rule (129) stands;
  * columns carry equal angle, unequal arc  -> equal-turn rule (131.5);
  * both uneven                             -> neither: the splits come from a
                                               bisection (12 deg) union, which is
                                               what FindTessellationSplits does.

The last line per face is the residual of each hypothesis: how far the predicted
boundary sits from the real one along the mid-line, worst case in mm.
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
WANT = [int(x) for x in sys.argv[2:]] or list(range(1, 32))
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
surfs = [f[0] for f in faces]


def geom(surf):
    if isinstance(surf, gp_Pln):
        from OCP.Geom import Geom_Plane
        return Geom_Plane(surf)
    lvl1 = surf.Surface()
    try:
        return lvl1.Surface()
    except AttributeError:
        return Geom_Plane(lvl1)


for k in WANT:
    if k > len(faces):
        continue
    surf = surfs[k - 1]
    if isinstance(surf, gp_Pln):
        continue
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
            mine.append((i, f))
    if len(mine) < 2:
        print("%4d  %d polys -- too few" % (k, len(mine)))
        continue

    # column boundaries = the u extents of the polygons themselves
    ub = []
    vlo, vhi = [], []
    for _, f in mine:
        pts = [uv(V[q]) for q in f]
        us = [p[0] for p in pts]
        vs = [p[1] for p in pts]
        ub += [min(us), max(us)]
        vlo.append(min(vs))
        vhi.append(max(vs))
    ub = np.array(sorted(ub))
    keep = [ub[0]]
    for x in ub[1:]:
        if x - keep[-1] > 1e-4 * max(1.0, abs(x)):
            keep.append(x)
    ub = np.array(keep)
    u0, u1 = float(ub[0]), float(ub[-1])
    vm = 0.5 * (float(np.median(vlo)) + float(np.median(vhi)))

    # mid-line: arc, turning, cumulative
    us = np.linspace(u0, u1, 4001)
    xyz = np.array([[float(c) for c in surf.Value(float(a), vm).Coord()] for a in us])
    seg = np.linalg.norm(np.diff(xyz, axis=0), axis=1)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    tan = np.diff(xyz, axis=0)
    tan /= np.maximum(np.linalg.norm(tan, axis=1, keepdims=True), 1e-12)
    dots = np.clip((tan[:-1] * tan[1:]).sum(axis=1), -1.0, 1.0)
    dth = np.degrees(np.arccos(dots))          # turning between consecutive segments
    # attribute each turning increment to the segment midpoint
    cumang = np.concatenate([[0.0], np.cumsum(dth)])
    arclen = float(cum[-1])
    totalang = float(cumang[-1])

    # per-column arc and angle
    arcs, angs = [], []
    for a, b in zip(ub[:-1], ub[1:]):
        i, j = int(np.searchsorted(us, a)), int(np.searchsorted(us, b))
        j = min(j, len(us) - 1)
        arcs.append(float(cum[j] - cum[i]))
        angs.append(float(cumang[min(j, len(cumang) - 1)] - cumang[min(i, len(cumang) - 1)]))
    arcs = np.array(arcs)
    angs = np.array(angs)
    n = len(arcs)

    # hypothesis residuals along the mid-line (mm)
    def resid(weight):
        w = np.concatenate([[0.0], np.cumsum(weight)])
        if w[-1] <= 0:
            return float("nan")
        frac = w / w[-1]
        pred = u0 + frac
        # invert: for each target fraction, find u where cumfrac == target
        out = []
        for t in np.linspace(0, 1, n + 1)[1:-1]:
            uu = float(np.interp(t, frac, us))
            # nearest real boundary in mm
            mm = float(np.min(np.abs(ub[1:-1] - uu))) * (arclen / max(u1 - u0, 1e-9))
            out.append(mm)
        return max(out) if out else 0.0

    seg_w = seg
    ang_w = np.concatenate([dth, [0.0]])[: len(seg)]
    r_arc = resid(seg_w)
    r_ang = resid(ang_w)

    print("%4d  polys %2d  cols %2d  arc %7.1f  turn %6.2f  per-col arc %s"
          % (k, len(mine), n, arclen, totalang,
             " ".join("%.0f" % x for x in arcs)))
    print("      per-col turn %s   CV(arc) %.2f  CV(turn) %.2f  resid eq-arc %.1f mm  eq-turn %.1f mm"
          % (" ".join("%.1f" % x for x in angs),
             float(arcs.std() / max(arcs.mean(), 1e-9)),
             float(angs.std() / max(angs.mean(), 1e-9)), r_arc, r_ang))
