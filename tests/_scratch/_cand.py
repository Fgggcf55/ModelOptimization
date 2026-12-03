"""Measure a candidate grid by building the real mesh, with the export ruler."""
import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.TopoDS import TopoDS
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.gp import gp_Pnt

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / "9.xbf")
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})

fid = int(sys.argv[1])
specs = sys.argv[2:]
surf, bounds, rev, loops, sides = faces[fid - 1]
srf = surf.Surface().Surface()
for spec in specs:
    nu, nv = (int(v) for v in spec.split(","))
    sides_copy = {k: dict(v) for k, v in sides.items()}
    samples = {}
    for k, entry in sides_copy.items():
        if not entry["segs"]:
            continue
        n = nu if k in (2, 3) else nv
        entry["cells"] = n
        for key, _ in entry["segs"]:
            samples[key] = C._edge_samples(TopoDS.Edge_s(edges.FindKey(key)), max(1, n), None)
    out = C._grid_mesh(surf, bounds, rev, sides_copy, samples)
    pos, tri = np.asarray(out[0], float), np.asarray(out[1])
    A = pos[tri]
    probes = np.concatenate([A.mean(1)[:, None], 0.5 * (A + np.roll(A, -1, axis=1))], 1).reshape(-1, 3)
    d = np.array([GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), srf).LowerDistance() for p in probes])
    print("face %2d %2d x %2d  mesh tris %3d  ruler max %6.3f  p99 %6.3f | model %s"
          % (fid, nu, nv, len(tri), d.max(), np.percentile(d, 99),
             tuple(round(v, 3) for v in C._cell_measure(surf, bounds, rev, nu, nv))))
