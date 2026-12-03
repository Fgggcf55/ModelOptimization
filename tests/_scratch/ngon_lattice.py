"""What lattice do MoI's exported n-gons sit on, per face?

    python tests/_scratch/ngon_lattice.py [def] [face ...]

For every MoI polygon that binds to a face, collect its vertices, project them
to the face's (u, v) parameter domain, and report:

  * per-polygon vertex counts and side lengths (a "15 full-width strips" reading
    has nv 4-7 and two v levels, a "125 mm leaf lattice" reading has ~4 nv with
    ~125 mm sides);
  * the u levels of the vertices, split by how many polygons share them.  A cell
    boundary is shared by exactly 2 neighbouring polygons; a boundary vertex that
    only sits inside one polygon (a trim-edge sampling point) is shared by 1.

The shared-level table is the *spec* for a graded layout: with the plate faces it
reproduces MoI's own u splits (3 narrow + 2 medium + 10 wide, see 06 §98.1).
"""
import sys
sys.path.insert(0, "tests")
sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.gp import gp_Pnt

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
WANT = [int(x) for x in sys.argv[2:]] or [23, 26, 27, 28]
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
V = np.stack([V[:, 0], -V[:, 2], V[:, 1]], axis=1)
print("MoI: %d verts %d polys" % (len(V), len(F)))

surfs = [f[0] for f in faces]
cache = {}


def uv(surf, p):
    pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), surf.Surface().Surface())
    if not pr.NbPoints():
        return None
    v = pr.LowerDistanceParameters()
    return float(v[0]), float(v[1])


def cluster(vals, tol):
    """Cluster near-equal values; returns (centre, count) sorted by centre."""
    vals = sorted(vals)
    out = []
    for x in vals:
        if out and x - out[-1][0] <= tol:
            c, n = out[-1]
            out[-1] = ((c * n + x) / (n + 1.0), n + 1)
        else:
            out.append((x, 1))
    return out


for k in WANT:
    surf = surfs[k - 1]
    mine = []
    for i, f in enumerate(F):
        ok = True
        for p in V[f]:
            pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), surf.Surface().Surface())
            if not pr.NbPoints() or pr.LowerDistance() > 0.5:
                ok = False
                break
        if ok:
            mine.append(i)
    if not mine:
        print("face %d: no polygon binds" % k)
        continue

    # how many polygons touch each vertex
    share = {}
    for i in mine:
        for vi in F[i]:
            share[vi] = share.get(vi, 0) + 1

    U = {1: [], 2: []}
    W = []
    for vi, cnt in share.items():
        r = uv(surf, V[vi])
        if not r:
            continue
        U[2 if cnt >= 2 else 1].append(r[0])
        W.append(r[1])

    sides = np.array([np.linalg.norm(V[F[i][(j + 1) % len(F[i])]] - V[F[i][j]])
                      for i in mine for j in range(len(F[i]))])
    nv = sorted({len(F[i]) for i in mine})
    print("\nface %2d  polys %d  verts %d  nv %s" % (k, len(mine), len(share), nv))
    print("  sides mm: min %.0f  p25 %.0f  med %.0f  p75 %.0f  max %.0f"
          % (sides.min(), np.percentile(sides, 25), np.median(sides),
             np.percentile(sides, 75), sides.max()))
    wc = cluster(W, 1e-6)
    print("  v levels %d: %s" % (len(wc), " ".join("%.4f" % c for c, _ in wc[:8])))
    for tag, name in ((2, "shared by 2+ polys (=cell boundary)"), (1, "in one poly only (=trim sampling)")):
        cc = cluster(U[tag], 1e-6)
        print("  u levels %s: %d" % (name, len(cc)))
        if len(cc) > 1:
            print("    %s" % " ".join("%.4f" % c for c, _ in cc))
            print("    steps %s" % " ".join("%.4f" % d for d in np.diff([c for c, _ in cc])))
