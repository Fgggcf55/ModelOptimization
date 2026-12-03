"""What a grid of n x m cells actually leaves behind, on one face, with the export's ruler.

    python tests/_scratch/grid_audit.py [def] [face] [u,m,v,...]

The settled counts come from the product path; this then re-lays the *same*
iso lines at other counts and grades each cell the way ``deviation.py`` grades a
triangle (centroid plus the three edge midpoints, distance to the face).  No
domain question: a grid face's trim is its own parameter rectangle, so every
cell it lays down is inside the domain by construction.
"""
import sys

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np
from pathlib import Path

from forgebridge import cad_cells as C, cad_source
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.gp import gp_Pnt

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
FACE = int(sys.argv[2]) if len(sys.argv) > 2 else 13
LADDER = sys.argv[3] if len(sys.argv) > 3 else "3"
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})
samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}


def gap(surf, pts):
    out = np.empty(len(pts))
    for i, p in enumerate(pts):
        pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), surf.Surface().Surface())
        out[i] = pr.LowerDistance() if pr.NbPoints() else 1e9
    return out


def probes(A):
    return np.concatenate([A.mean(1, keepdims=True),
                           (A + np.roll(A, -1, axis=1)) * 0.5], axis=1)


def axis_params(surf, bounds, axis, n):
    curve, a, b = C._iso(surf, bounds, axis, 0.5)
    return C._parameters(curve, n, a, b)


def audit(surf, bounds, rev, nu, nv):
    au = axis_params(surf, bounds, 0, nu)
    av = axis_params(surf, bounds, 1, nv)
    uu, vv = np.meshgrid(au, av, indexing="xy")
    pos, nrm = C._surface_points(surf, uu.ravel(), vv.ravel(), rev)
    ids = np.arange(len(pos)).reshape(nv + 1, nu + 1)
    quads = np.stack(
        [ids[:-1, :-1], ids[:-1, 1:], ids[1:, :-1]], axis=-1
    ).reshape(-1, 3)
    other = np.stack(
        [ids[:-1, 1:], ids[1:, 1:], ids[1:, :-1]], axis=-1
    ).reshape(-1, 3)
    A = np.concatenate([pos[quads], pos[other]])
    N = np.concatenate([nrm[quads], nrm[other]])
    d = gap(surf, probes(A).reshape(-1, 3)).reshape(len(A), -1).max(1)
    e = np.stack([np.linalg.norm(A[:, 1] - A[:, 0], axis=1),
                  np.linalg.norm(A[:, 2] - A[:, 1], axis=1),
                  np.linalg.norm(A[:, 0] - A[:, 2], axis=1)], 1)
    area = 0.5 * np.linalg.norm(np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]), axis=1)
    # Facet tilt: the triangle's own plane against the normals its corners carry.
    flat = np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0])
    flat /= np.maximum(np.linalg.norm(flat, axis=1, keepdims=True), 1e-30)
    ref = N.mean(1)
    ref /= np.maximum(np.linalg.norm(ref, axis=1, keepdims=True), 1e-30)
    tilt = np.degrees(np.arccos(np.clip(np.abs((flat * ref).sum(1)), -1, 1)))
    return d, e.max(1), area.sum(), tilt


surf, bounds, rev, loops, sides = faces[FACE - 1]
print("face %d  type %d  bounds %s  kind %s"
      % (FACE, int(surf.GetType()), np.round(np.reshape(bounds, (2, 2)), 3).tolist(),
         "grid %dx%d" % (sides[2]["cells"], sides[0]["cells"]) if sides else
         ("trim" if sides is None else "plane")))
if not sides:
    raise SystemExit("not a grid face")
print("  u    v   tris   p50    p90    max   tilt50 tilt90 tiltmax  maxedge  area m2")
for spec in LADDER.split(";"):
    nu, nv = (int(v) for v in spec.split(","))
    d, edge, area, tilt = audit(surf, bounds, rev, nu, nv)
    print("%3d %4d %6d  %6.3f %6.3f %6.3f  %6.1f %6.1f %6.1f  %8.1f  %7.3f"
          % (nu, nv, 2 * nu * nv, *np.percentile(d, [50, 90, 100]),
             *np.percentile(tilt, [50, 90, 100]), edge.max(), area / 1e6))
