"""Two rulers on the same grid: true distance to the face, and the tangent offset.

    python tests/_scratch/tan_audit.py [def] [face] [u,m,v,...]

The export grades a cell by projecting its centroid and edge midpoints onto the
face, which costs a surface solver per probe.  The offset against the tangent
plane at the same (u, v) is what that projection collapses to when the cell is
small, and it costs one surface evaluation.  This prints both so the cheap one
can be trusted, or not.
"""
import sys

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np
from pathlib import Path

from forgebridge import cad_cells as C, cad_source
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.gp import gp_Pnt

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
FACE = int(sys.argv[2]) if len(sys.argv) > 2 else 12
LADDER = sys.argv[3] if len(sys.argv) > 3 else "32,2;16,1;8,1"
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})
surf, bounds, rev, loops, sides = faces[FACE - 1]
srf = surf.Surface().Surface()


def grid(nu, nv):
    line, a, b = C._iso(surf, bounds, 0, 0.5)
    us = C._parameters(line, nu, a, b)
    line, a, b = C._iso(surf, bounds, 1, 0.5)
    vs = C._parameters(line, nv, a, b)
    uu, vv = np.meshgrid(us, vs, indexing="xy")
    pos, nrm = C._surface_points(surf, uu.ravel(), vv.ravel(), rev)
    return us, vs, uu, vv, pos.reshape(nv + 1, nu + 1, 3), nrm.reshape(nv + 1, nu + 1, 3)


def cells(nu, nv):
    us, vs, uu, vv, P, N = grid(nu, nv)
    I, J = np.meshgrid(np.arange(nv), np.arange(nu), indexing="ij")
    A, B, Cc, D = P[I, J], P[I, J + 1], P[I + 1, J + 1], P[I + 1, J]
    nA, nB, nC, nD = N[I, J], N[I, J + 1], N[I + 1, J + 1], N[I + 1, J]
    u0, u1 = uu[I, J], uu[I, J + 1]
    v0, v1 = vv[I, J], vv[I + 1, J]
    um, vm = (u0 + u1) * 0.5, (v0 + v1) * 0.5
    ref = [(A + B) * 0.5, (B + Cc) * 0.5, (Cc + D) * 0.5, (D + A) * 0.5, (A + Cc) * 0.5,
           (A + B + Cc) / 3.0, (A + Cc + D) / 3.0, (B + Cc + D) / 3.0, (B + D + A) / 3.0]
    uv = [(um, v0), (u1, vm), (um, v1), (u0, vm), (um, vm),
          ((u0 + 2 * u1) / 3, (2 * v0 + v1) / 3), ((2 * u0 + u1) / 3, (v0 + 2 * v1) / 3),
          ((2 * u1 + u0) / 3, (v0 + 2 * v1) / 3), ((u1 + 2 * u0) / 3, (2 * v0 + v1) / 3)]
    pts = np.stack(ref).reshape(len(ref), nv, nu, 3)
    here, nrm = C._surface_points(
        surf, np.stack([uv[k][0].ravel() for k in range(9)]).ravel(),
        np.stack([uv[k][1].ravel() for k in range(9)]).ravel(), rev)
    here = here.reshape(9, nv, nu, 3)
    nrm = nrm.reshape(9, nv, nu, 3)
    off = np.stack([np.abs(((pts[k] - here[k]) * nrm[k]).sum(-1)) for k in range(9)])
    proj = np.empty(9 * nv * nu)
    for k, p in enumerate(pts.reshape(-1, 3)):
        pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*map(float, p)), srf)
        proj[k] = pr.LowerDistance() if pr.NbPoints() else 1e9
    proj = proj.reshape(9, nv, nu)
    return off.max(), proj.max()


print("face %d  settled %d x %d" % (FACE, sides[2]["cells"], sides[0]["cells"]))
print("   u    v   tangent   project   ratio")
for spec in LADDER.split(";"):
    nu, nv = (int(v) for v in spec.split(","))
    t, p = cells(nu, nv)
    print("%4d %4d  %7.3f  %8.3f  %5.2f" % (nu, nv, t, p, t / max(p, 1e-9)))
