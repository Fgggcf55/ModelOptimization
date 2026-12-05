"""Split the V1 cell gap into "finer than MoI" and "we cut n-gons into quads".

    python tests/_scratch/ngon_audit.py [def] [angle]

``cell_ledger.py`` reports 742 cells against MoI's 481 polygons and calls the
difference a mix of density and shape.  It never checked the second half, and
face 20 shows why that matters: MoI ships one 64-gon there, we ship 32 "cells"
which are just our quad pairing of a 64-triangle boundary triangulation.  So
the ledger's cell number for a plane face is bookkeeping, not structure.

This probe measures, per face:

  corners / collinear / real   MoI polygon corners, how many are straight-angle
                               (T-vertices from a neighbour's columns), and how
                               many are genuine cell corners;
  +-tris, +-cells              against ours;
  verdict                      density (our triangles exceed MoI's, so we really
                               are finer) vs shape (triangles agree, cells do
                               not, so it is the quad-for-n-gon bookkeeping).

It also checks face 20's interior directly: if every MoI corner lies on the CAD
boundary loop, the face is a root leaf and has no interior grid at all.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
TOL = 5.0
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
extras = {}
counts, _ = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, extras)
samples = {k: C._edge_samples(edges.FindKey(k), n, extras.get(k)) for k, n in counts.items()}
owner = np.array(json.loads(Path("tests/_scratch/_out/moi_owner.json").read_text())["owner"])

V, F = [], []
for line in open("D:/moi_capture/_oracle/hull4_moi.obj", encoding="utf-8", errors="ignore"):
    if line.startswith("v "):
        V.append([float(x) for x in line.split()[1:4]])
    elif line.startswith("f "):
        F.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
V = np.array(V)
V = np.stack([V[:, 0], -V[:, 2], V[:, 1]], axis=1)


def flat_corners(Q):
    m = len(Q)
    flat = 0
    for k in range(m):
        a, b, c = Q[(k - 1) % m], Q[k], Q[(k + 1) % m]
        e0, e1 = a - b, c - b
        n0, n1 = np.linalg.norm(e0), np.linalg.norm(e1)
        if n0 < 1e-9 or n1 < 1e-9:
            flat += 1
            continue
        ang = np.degrees(np.arccos(np.clip(e0.dot(e1) / (n0 * n1), -1, 1)))
        if abs(180.0 - ang) < TOL:
            flat += 1
    return flat


print("%4s %-6s %5s %5s %6s | %5s %5s %5s %5s %5s | %s"
      % ("face", "kind", "corn", "flat", "real", "poly", "tris", "cells", "corner", "flat",
         "verdict"))
tot = dict(cells=0, tris=0, polys=0, mtris=0, corners=0, flat=0, dens_c=0, dens_t=0, shape_c=0)
rows = []
for k, (surf, bounds, rev, loops, sides) in enumerate(faces):
    if sides:
        p, t, n = C._grid_mesh(surf, bounds, rev, sides, samples)
        cells = int(sides[2]["cells"]) * int(sides[0]["cells"])
        kind = "%dx%d" % (sides[2]["cells"], sides[0]["cells"])
    elif sides is None:
        p, t, n = C._trim_mesh(surf, bounds, rev, loops, samples)
        cells = max(len(t) // 2, 1)
        kind = "trim"
    else:
        p, t, n = C._plane_mesh(surf, rev, loops, samples)[:3]
        cells = max(len(t) // 2, 1)
        kind = "plane"
    idx = np.nonzero(owner == k)[0]
    polys = len(idx)
    mtris = int(sum(len(F[i]) - 2 for i in idx))
    corners = int(sum(len(F[i]) for i in idx))
    flat = int(sum(flat_corners(V[F[i]]) for i in idx))
    dtr = len(t) - mtris
    dce = cells - polys
    # A face can be both: 15x2 against 15x1 carries 5 extra triangles (one extra
    # row) and 15 extra cells (the row plus the quad pairing).  Credit triangles
    # first -- a cell only counts as "finer than MoI" if it also brought a
    # triangle -- and put the rest down to the quad-for-n-gon bookkeeping.
    dens_c = min(max(dce, 0), max(dtr, 0))
    shape_c = max(dce, 0) - dens_c
    if not polys:
        verdict = "-"
    elif dens_c == 0:
        verdict = "shape"
    elif shape_c == 0:
        verdict = "density"
    else:
        verdict = "both"
    tot["cells"] += cells
    tot["tris"] += len(t)
    tot["polys"] += polys
    tot["mtris"] += mtris
    tot["corners"] += corners
    tot["flat"] += flat
    if verdict in ("density", "both"):
        tot["dens_t"] += max(dtr, 0)
        tot["dens_c"] += dens_c
    if verdict in ("shape", "both"):
        tot["shape_c"] += shape_c
    rows.append((dce, k + 1, kind, corners, flat, polys, len(t), mtris, cells, dtr, verdict,
                 dens_c, shape_c))
    print("%4d %-6s %5d %5d %6d | %5d %5d %5d %5d %5d | %s %+d"
          % (k + 1, kind, corners, flat, corners - flat, polys, len(t), cells, corners, flat,
             verdict, dtr))

print("%4s %-6s %5d %5d %6d | %5d %5d %5d %5d %5d |"
      % ("tot", "", tot["corners"], tot["flat"], tot["corners"] - tot["flat"],
         tot["polys"], tot["tris"], tot["cells"], tot["corners"], tot["flat"]))
print()
pos = [r for r in rows if r[0] > 0]
neg = [r for r in rows if r[0] < 0]
print("surplus %d cells on %d faces, deficit %d on %d, net %d"
      % (sum(r[0] for r in pos), len(pos), sum(r[0] for r in neg), len(neg),
         sum(r[0] for r in rows)))
print("surplus = %d density (carries triangles) + %d quad-for-n-gon (does not)"
      % (tot["dens_c"], tot["shape_c"]))
print("triangle gap %+d = %+d on the density faces, %+d everywhere else"
      % (tot["tris"] - tot["mtris"],
         sum(min(r[9], r[11]) for r in rows if r[11] > 0),
         sum(r[9] for r in rows if r[11] == 0)))

# face 20: is every MoI corner on the CAD boundary loop?
#
# Distance to the loop's *segments*, not to its sample points: one side of this
# plane is 1,575 mm long and carries a single sample at each end, so a corner
# sitting dead on that side would read 650 mm from the nearest sample while
# being exactly on the boundary.  The first version of this check made that
# mistake and reported 50 interior corners that do not exist.
print()
for n in (20,):
    surf, bounds, rev, loops, sides = faces[n - 1]
    worst, off, npts = 0.0, 0, 0
    idx = np.nonzero(owner == n - 1)[0]
    segs = []
    for lp in loops:
        chain = np.vstack([samples[kk][::-1] if rv else samples[kk] for kk, rv in lp])
        segs.append(np.stack([chain, np.roll(chain, -1, axis=0)], axis=1))
    segs = np.vstack(segs)

    def seg_dist(q):
        a, b = segs[:, 0], segs[:, 1]
        ab = b - a
        t = np.clip(((q - a) * ab).sum(1) / np.maximum((ab * ab).sum(1), 1e-12), 0.0, 1.0)
        return np.min(np.linalg.norm(a + t[:, None] * ab - q, axis=1))

    for i in idx:
        for j in F[i]:
            d = seg_dist(V[j])
            npts += 1
            worst = max(worst, d)
            off += d > 0.05
    print("face %d: %d polygons, %d corners, %d further than 0.05 mm from the CAD loop"
          % (n, len(idx), npts, off))
    print("        worst distance %.3f mm   (0 => no interior structure, a root leaf)"
          % worst)
    # The loop is a chord polyline, so a corner dead on a 1,575 mm side can still
    # read 0.8 mm from it.  The truth is the edge curve: project every corner
    # onto the loop's eight curves and take the nearest.
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.GeomAPI import GeomAPI_ProjectPointOnCurve
    from OCP.gp import gp_Pnt
    from OCP.TopoDS import TopoDS

    curves = [
        BRepAdaptor_Curve(TopoDS.Edge_s(edges.FindKey(k)))
        for lp in loops
        for k, _ in lp
    ]
    dd = []
    for i in idx:
        for j in F[i]:
            g = gp_Pnt(*[float(x) for x in V[j]])
            best = 1e9
            for cu in curves:
                pr = GeomAPI_ProjectPointOnCurve(g, cu.Curve().Curve())
                if pr.NbPoints():
                    best = min(best, pr.LowerDistance())
            dd.append(best)
    dd = np.array(dd)
    print("        %d corners projected onto the %d edge curves: max %.4f mm, >0.05: %d"
          % (len(dd), len(curves), dd.max(), int((dd > 0.05).sum())))
