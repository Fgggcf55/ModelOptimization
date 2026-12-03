"""Compare _cell_measure against the export ruler on the mesh _grid_mesh builds."""
import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.gp import gp_Pnt

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / "9.xbf")
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})
samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}

for fid in (11, 13, 14, 22, 23, 26):
    surf, bounds, rev, loops, sides = faces[fid - 1]
    nu, nv = sides[2]["cells"], sides[0]["cells"]
    out = C._grid_mesh(surf, bounds, rev, sides, samples)
    pos, tri = out[0], out[1]
    A = np.asarray(pos, float)[np.asarray(tri)]
    mid = A.mean(1)
    cen = np.stack([A.mean(1)] + [0.5 * (A[:, i] + A[:, (i + 1) % 3]) for i in range(3)], 1)
    srf = surf.Surface().Surface()
    dist = np.array([[GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), srf).LowerDistance()
                      for p in row] for row in cen])
    print("face %2d %d x %d  mesh tris %d  ruler max %.3f  p99 %.3f | _cell_measure %s"
          % (fid, nu, nv, len(tri), dist.max(), np.percentile(dist, 99),
             tuple(round(v, 3) for v in C._cell_measure(surf, bounds, rev, nu, nv))))
