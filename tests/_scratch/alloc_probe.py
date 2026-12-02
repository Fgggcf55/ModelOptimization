"""For one face, which (nu, nv) keeps the facets closest to the surface?

Samples the surface inside every cell and compares the cell's plane with the
surface normal there, so the answer does not depend on how the mesher splits a
quad into triangles.
"""
import sys
sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np
from pathlib import Path

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
face_no = int(sys.argv[1])
doc, label = cad_source.read_definition(STORE / "9.xbf")
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
surf, bounds, reverse, loops, sides = faces[face_no - 1]
u0, u1, v0, v1 = bounds


def dev(nu, nv):
    us = u0 + (u1 - u0) * np.arange(nu + 1) / nu
    vs = v0 + (v1 - v0) * np.arange(nv + 1) / nv
    U, V = np.meshgrid(us, vs, indexing="xy")
    p, n, g, s = C._surface_points(surf, U.ravel(), V.ravel(), False, report=True)
    p = np.asarray(p).reshape(nv + 1, nu + 1, 3)
    n = np.asarray(n).reshape(nv + 1, nu + 1, 3)
    worst, tot, area = 0.0, [], 0.0
    for j in range(nv):
        for i in range(nu):
            quad = np.array([p[j, i], p[j, i + 1], p[j + 1, i + 1], p[j + 1, i]])
            fn = np.cross(quad[2] - quad[0], quad[3] - quad[1])
            if np.linalg.norm(fn) < 1e-15:
                continue
            fn /= np.linalg.norm(fn)
            fn = fn if C._facing(quad, np.arange(4).reshape(1, -1), n[[j, j, j + 1, j + 1],
                                                                [i, i + 1, i + 1, i]])[0] > 0 else -fn
            cn = (n[j, i] + n[j, i + 1] + n[j + 1, i + 1] + n[j + 1, i])
            cn /= max(np.linalg.norm(cn), 1e-15)
            a = np.degrees(np.arccos(np.clip(abs(fn @ cn), -1, 1)))
            ar = np.linalg.norm(np.cross(quad[1] - quad[0], quad[2] - quad[0])) / 2
            tot.append((a, ar))
            area += ar
    tot = np.array(tot)
    if not len(tot):
        return 0.0, 0.0, 0.0
    w = tot[:, 1] / max(tot[:, 1].sum(), 1e-15)
    return float(np.sum(tot[:, 0] * w)), float(np.percentile(tot[:, 0], 90)), area


print("face %d bounds %s" % (face_no, np.round(bounds, 3)))
for nu, nv in ((1, 6), (6, 1), (1, 7), (7, 1), (2, 6), (6, 2), (3, 5), (5, 3),
               (1, 12), (1, 8), (8, 1), (2, 12), (12, 1)):
    m, p90, area = dev(nu, nv)
    print("  nu %2d nv %2d  area-weighted mean %5.1f  p90 %5.1f  area %.0f" % (nu, nv, m, p90, area))
