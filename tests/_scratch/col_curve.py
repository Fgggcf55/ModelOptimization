"""Per-column turning at several iso-curves (v = 0 .25 .5 .75 1).

Round 15 (section 132) found the columns form a halving cascade that stops just
under 12 deg on the MID-line of face 21/22, but face 23's tip cells stop at 4-5 deg
geometrically -- unless the criterion is not the mid-line.  This prints, for the
same column boundaries, the turning carried at v = 0, .25, .5, .75, 1 and the max,
which is what a "worst iso-curve" criterion would see.

    python tests/_scratch/col_curve.py [def] [face ...]
"""
import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.gp import gp_Pnt, gp_Pln

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
WANT = [int(x) for x in sys.argv[2:]] or [21, 22, 23, 26]
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
V, F = [], []
for line in open("D:/moi_capture/_oracle/hull4_moi.obj"):
    if line.startswith("v "): V.append([float(x) for x in line.split()[1:4]])
    elif line.startswith("f "): F.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
V = np.array(V); V = np.stack([V[:, 0], -V[:, 2], V[:, 1]], axis=1)
surfs = [f[0] for f in faces]

def geom(s):
    if isinstance(s, gp_Pln):
        from OCP.Geom import Geom_Plane; return Geom_Plane(s)
    l = s.Surface()
    return l.Surface() if hasattr(l, "Surface") else l

for k in WANT:
    surf = surfs[k - 1]
    if isinstance(surf, gp_Pln): continue
    G = geom(surf)
    def uv(p):
        pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*[float(x) for x in p]), G)
        if not pr.NbPoints(): return None
        a, b = pr.LowerDistanceParameters(); return float(a), float(b), float(pr.LowerDistance())
    mine = []
    for i, f in enumerate(F):
        if all((r := uv(V[q])) is not None and r[2] <= 0.5 for q in f): mine.append(f)
    if len(mine) < 2: continue
    ub, vlo, vhi = [], [], []
    for f in mine:
        pts = [uv(V[q]) for q in f]
        us = [p[0] for p in pts]; vs = [p[1] for p in pts]
        ub += [min(us), max(us)]; vlo.append(min(vs)); vhi.append(max(vs))
    ub = np.array(sorted(ub)); keep = [ub[0]]
    for x in ub[1:]:
        if x - keep[-1] > 1e-4 * max(1.0, abs(x)): keep.append(x)
    ub = np.array(keep); u0, u1 = float(ub[0]), float(ub[-1])
    v0, v1 = float(np.median(vlo)), float(np.median(vhi))
    print("face %d  cols %d  u[%.4f,%.4f] v[%.4f,%.4f]" % (k, len(ub) - 1, u0, u1, v0, v1))
    rows = {}
    for t in (0.0, 0.25, 0.5, 0.75, 1.0):
        vm = v0 + t * (v1 - v0)
        us = np.linspace(u0, u1, 3001)
        xyz = np.array([[float(c) for c in surf.Value(float(a), vm).Coord()] for a in us])
        seg = np.linalg.norm(np.diff(xyz, axis=0), axis=1)
        tan = np.diff(xyz, axis=0); tan /= np.maximum(np.linalg.norm(tan, axis=1, keepdims=True), 1e-12)
        dth = np.degrees(np.arccos(np.clip((tan[:-1] * tan[1:]).sum(axis=1), -1.0, 1.0)))
        cum = np.concatenate([[0.0], np.cumsum(dth)])
        vals = []
        for a, b in zip(ub[:-1], ub[1:]):
            i = int(np.searchsorted(us, a)); j = min(int(np.searchsorted(us, b)), len(cum) - 1)
            vals.append(float(cum[j] - cum[i]))
        rows[t] = vals
        print("  v=%.2f turn %s  (max %.2f)" % (t, " ".join("%5.2f" % x for x in vals), max(vals)))
    mx = [max(rows[t][i] for t in rows) for i in range(len(rows[0.0]))]
    print("  worst-curve  %s  (max %.2f)" % (" ".join("%5.2f" % x for x in mx), max(mx)))
