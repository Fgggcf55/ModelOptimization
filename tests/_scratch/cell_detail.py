"""Anatomy of one grid cell: corners, triangles, probes, and the surface inside it."""
import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app"); sys.path.insert(0, "tests/_scratch")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.gp import gp_Pnt

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
FI = int(sys.argv[2]) if len(sys.argv) > 2 else 23
CELL = int(sys.argv[3]) if len(sys.argv) > 3 else 4
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, _ = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})
samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}
surf, bounds, rev, loops, sides = faces[FI - 1]
surface = surf.Surface().Surface()
pos, tri, normal = C._grid_mesh(surf, bounds, rev, sides, samples)
pos = np.asarray(pos, float)
rows, cols = sides[0]["cells"], sides[2]["cells"]
print("face %d: nv=%d nu=%d, uv bounds %s" % (FI, rows, cols, np.round(bounds, 3).tolist()))

def gap(p):
    pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*map(float, p)), surface)
    return pr.LowerDistance() if pr.NbPoints() else np.inf

cell_tris = tri[2 * CELL: 2 * CELL + 2]
pts = pos[np.unique(cell_tris)]
print("cell %d corners (mm):" % CELL)
for p in pts:
    print("   ", np.round(p, 1).tolist())
uv = np.asarray(C._surface_uv(surf, bounds, [np.unique(np.round(pos[cell_tris].reshape(-1, 3), 6), axis=0)])[0], float)
print("corner uv:", np.round(uv, 4).tolist())
print("uv bbox:", np.round(uv.min(0), 4).tolist(), np.round(uv.max(0), 4).tolist())

for k, t in enumerate(cell_tris):
    A = pos[t]
    e = np.linalg.norm(np.roll(A, -1, axis=0) - A, axis=1)
    probes = np.concatenate([A.mean(0, keepdims=True), (A + np.roll(A, -1, axis=0)) * 0.5])
    d = [gap(p) for p in probes]
    print(" tri %d edges %s  probes dev %s"
          % (k, np.round(e, 0).tolist(), np.round(d, 1).tolist()))

# bilinear vs surface inside the cell's uv box
lo, hi = uv.min(0), uv.max(0)
n = 7
gs, gt = np.meshgrid(np.linspace(0, 1, n), np.linspace(0, 1, n))
uu = lo[0] + (hi[0] - lo[0]) * gs.ravel()
vv = lo[1] + (hi[1] - lo[1]) * gt.ravel()
real, _ = C._surface_points(surf, uu, vv, rev)
real = np.asarray(real, float).reshape(n, n, 3)
# plane through the cell's three anchor corners (first triangle)
A = pos[cell_tris[0]]
nrm = np.cross(A[1] - A[0], A[2] - A[0])
nrm /= np.linalg.norm(nrm)
off = np.einsum("ijk,k->ij", real - A[0], nrm)
print("surface vs first triangle's plane inside the cell (mm):")
print(np.round(np.abs(off) * 1000, 1))
