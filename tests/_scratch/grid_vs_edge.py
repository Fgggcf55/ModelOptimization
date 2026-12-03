"""Separate the face lattice from the edge samples by how many strips share a vertex.

    python tests/_scratch/grid_vs_edge.py [def] [face ...]

Every polygon of the plate faces is a full-height strip, so *all* its vertices sit
on the two long edges.  That makes "u values of the boundary vertices" useless as
a discriminator: the lattice endpoints are in there too, which is why section
127.1's subset test came out 14/14 and told us nothing.

The discriminator instead is sharing: a lattice line's endpoint is used by the two
strips on either side of it (share 2), while an edge sample in the middle of one
strip's edge is used by that strip only (share 1).  So

  * share >= 2 -> the u lattice (the cell boundaries);
  * share == 1 -> the boundary sampler's own points.

If the sampler is independent of the lattice, the share-1 points should sit at
their own pitch and drift across the lattice; if the lattice is *derived* from the
boundary, every share-1 point should land on a lattice line.
"""
import sys
sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.Geom import Geom_Plane
from OCP.gp import gp_Pnt, gp_Pln

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
WANT = [int(x) for x in sys.argv[2:]] or [23, 26]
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


def geom(surf):
    if isinstance(surf, gp_Pln):
        return Geom_Plane(surf)
    lvl1 = surf.Surface()
    try:
        return lvl1.Surface()
    except AttributeError:
        return Geom_Plane(lvl1)


def cluster(vals, tol):
    out = []
    for x in sorted(vals):
        if out and x - out[-1][0] <= tol:
            c, n = out[-1]
            out[-1] = ((c * n + x) / (n + 1.0), n + 1)
        else:
            out.append((x, 1))
    return [c for c, _ in out]


for k in WANT:
    surf = faces[k - 1][0]
    if isinstance(surf, gp_Pln):
        print("face %d: plane, skipped" % k)
        continue
    gs = geom(surf)
    us = np.linspace(0.0, 1.0, 2001)
    pts = [np.array(surf.Value(float(a), 0.5).Coord()) for a in us]
    arclen = float(np.linalg.norm(np.diff(np.array(pts), axis=0), axis=1).sum())

    mine = []
    for i, f in enumerate(F):
        ok = True
        for p in V[f]:
            pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), gs)
            if not pr.NbPoints() or pr.LowerDistance() > 0.5:
                ok = False
                break
        if ok:
            mine.append(i)
    if not mine:
        print("face %d: no polygon binds" % k)
        continue

    share = {}
    for i in mine:
        for vi in F[i]:
            share[vi] = share.get(vi, 0) + 1

    rows = []
    for vi, s in share.items():
        pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*V[vi]), gs)
        if pr.NbPoints() and pr.LowerDistance() < 0.5:
            a, b = pr.LowerDistanceParameters()
            rows.append((float(a), float(b), s))

    lat = cluster([u for u, v, s in rows if s >= 2], 1e-4)
    samp = cluster([u for u, v, s in rows if s == 1], 1e-4)
    scale = arclen  # u span is 1.0 on these faces
    lat = np.array(lat)
    samp = np.array(samp)

    print("\nface %2d  polys %2d  mid-len %.1f mm" % (k, len(mine), arclen))
    print("  lattice lines (share>=2) : %2d  gaps mm: %s"
          % (len(lat) - 1, " ".join("%.0f" % x for x in np.diff(lat) * scale)))
    print("  edge samples (share==1)  : %2d" % len(samp))
    if len(lat) > 1 and len(samp):
        d_lat = np.array([np.abs(lat - s).min() for s in samp]) * scale
        d_samp = np.array([np.abs(samp - l).min() for l in lat]) * scale
        print("  sample -> nearest lattice line : median %.1f  p90 %.1f  max %.1f mm"
              % (np.median(d_lat), np.percentile(d_lat, 90), d_lat.max()))
        print("  lattice -> nearest sample      : median %.1f  max %.1f mm"
              % (np.median(d_samp), d_samp.max()))
        print("  samples within 1 mm of a line  : %d / %d"
              % (int((d_lat < 1.0).sum()), len(d_lat)))
        # the pitch of the samples themselves, on the u axis
        if len(samp) > 2:
            print("  sample pitch mm: %s" % " ".join("%.0f" % x for x in np.diff(samp) * scale))
