"""Sweep one direction's cell count and read the facet error of the cells.

    python tests/_scratch/facet_sweep.py <def> <angle> <face[,face...]> [axis]

For each face it builds a plain tensor grid n x m (m = the count the mesher
currently picks for the other direction) and reports, area weighted, how far
each quad's own plane sits from the surface normal at its corners.  That is the
same number facet_by_face.py reads off the finished mesh, but here it is a pure
function of n, so the crossing point of any threshold can be seen.
"""
import sys
sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np
from pathlib import Path

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")


def grid_err(surf, bounds, nu, nv):
    u0, u1, v0, v1 = bounds
    us = u0 + (u1 - u0) * np.arange(nu + 1) / nu
    vs = v0 + (v1 - v0) * np.arange(nv + 1) / nv
    U, V = np.meshgrid(us, vs, indexing="xy")
    p, nrm, guessed, speed = C._surface_points(
        surf, U.ravel(), V.ravel(), False, report=True)
    p = np.asarray(p, float).reshape(nv + 1, nu + 1, 3)
    nrm = np.asarray(nrm, float).reshape(nv + 1, nu + 1, 3)
    ang, area = [], []
    for j in range(nv):
        for i in range(nu):
            q = np.array([p[j, i], p[j, i + 1], p[j + 1, i + 1], p[j + 1, i]])
            fn = np.cross(q[2] - q[0], q[3] - q[1])
            L = np.linalg.norm(fn)
            if L < 1e-12:
                continue
            fn /= L
            cn = (nrm[j, i] + nrm[j, i + 1] + nrm[j + 1, i + 1] + nrm[j + 1, i])
            cn /= max(np.linalg.norm(cn), 1e-15)
            a = np.degrees(np.arccos(np.clip(abs(fn @ cn), -1, 1)))
            ar = (np.linalg.norm(np.cross(q[1] - q[0], q[2] - q[0]))
                  + np.linalg.norm(np.cross(q[2] - q[0], q[3] - q[0]))) / 2
            ang.append(a)
            area.append(ar)
    ang = np.array(ang)
    area = np.array(area)
    if not len(ang) or area.sum() <= 0:
        return None
    w = area / area.sum()
    o = np.argsort(ang)
    c = np.cumsum(w[o])
    return (float(np.sum(ang * w)),
            float(ang[o][np.searchsorted(c, 0.9)]),
            float(ang.max()),
            float(w[ang > 12.0].sum()))


ident = int(sys.argv[1])
angle = float(sys.argv[2])
want = [int(x) for x in sys.argv[3].split(",")]
axis = int(sys.argv[4]) if len(sys.argv) > 4 else 0

doc, label = cad_source.read_definition(STORE / ("%d.xbf" % ident))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (angle, 0.0, 35.0), 480000, {})

for i, (surf, bounds, rev, loops, sides) in enumerate(faces):
    if not sides or (i + 1) not in want:
        continue
    cur = (sides[2]["cells"], sides[0]["cells"])
    print("face %d   bounds %s   current %dx%d"
          % (i + 1, np.round(bounds, 3), cur[0], cur[1]))
    m = cur[1 - axis]
    print("     n   mean    p90     max   %%area>12")
    for n in (1, 2, 3, 5, 6, 8, 10, 11, 12, 14, 15, 16, 18, 20, 24, 32):
        nu, nv = (n, m) if axis == 0 else (m, n)
        r = grid_err(surf, bounds, nu, nv)
        if r is None:
            print("%6d   (degenerate)" % n)
            continue
        print("%6d %6.2f %6.2f %7.2f %8.0f" % (n, r[0], r[1], r[2], 100 * r[3]))
