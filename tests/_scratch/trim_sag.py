"""Sweep the initial BRepMesh deflection of a trim face (``_TRIM_SAG * chord``).

    python tests/_scratch/trim_sag.py [def] [angle] [sag,...] [mm]

The 6 -> 12 mm sweep of FB_TRIM_MM only moved 104 triangles, so the floor is not
what sets faces 24/25: the initial surface mesh is.  This holds the floor at
``mm`` and walks the multiplier, reporting only the trim faces that carry the
part (and the part's total count), which is enough to see who owns the density.
"""
import os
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
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
SAGS = [float(x) for x in (sys.argv[3] if len(sys.argv) > 3 else "0.8,1.5,2.5,4").split(",")]
MM = sys.argv[4] if len(sys.argv) > 4 else "6.0"
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, {})
samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}


def gap(surf, pts):
    out = np.empty(len(pts))
    srf = surf.Surface().Surface()
    for i, p in enumerate(pts):
        pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), srf)
        out[i] = pr.LowerDistance() if pr.NbPoints() else 1e9
    return out


def probes(A):
    return np.concatenate([A.mean(1, keepdims=True),
                           (A + np.roll(A, -1, axis=1)) * 0.5], axis=1)


os.environ["FB_TRIM_MM"] = MM
for sag in SAGS:
    C._TRIM_SAG = sag
    total, per24, per25 = 0, None, None
    for i, (surf, bounds, rev, loops, sides) in enumerate(faces):
        if sides:
            p, t, n = C._grid_mesh(surf, bounds, rev, sides, samples)
        elif sides is None:
            p, t, n = C._trim_mesh(surf, bounds, rev, loops, samples)
        else:
            p, t, n = C._plane_mesh(surf, rev, loops, samples)[:3]
        total += len(t)
        if i + 1 in (24, 25):
            A = np.asarray(p, float)[np.asarray(t)]
            d = gap(surf, probes(A).reshape(-1, 3)).reshape(len(t), -1).max(1)
            if i + 1 == 24:
                per24 = (len(t), float(np.percentile(d, 50)), float(d.max()))
            else:
                per25 = (len(t), float(np.percentile(d, 50)), float(d.max()))
    print("FB_TRIM_SAG=%-4g mm=%s  tris %5d | f24 %4d p50 %.2f max %.2f | f25 %4d p50 %.2f max %.2f"
          % (sag, MM, total, *per24, *per25))
