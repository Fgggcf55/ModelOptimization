"""Walk the trim-face knobs and read the part against the export ruler.

    python tests/_scratch/trim_sweep.py [def] [angle] [sag@mm,...]

``_trim_mesh`` builds its first mesh at ``sag * chord`` and then holds the
middle to ``max(tol * rim sag, mm)``.  Neither number decides faces 24/25 alone,
so this walks both and grades every triangle the way the export ruler does.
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
SPEC = sys.argv[3] if len(sys.argv) > 3 else "0.8@6"
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, {})
samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}


def gap(surf, pts):
    out = np.empty(len(pts))
    if isinstance(surf, BRepAdaptor_Surface):
        srf = surf.Surface().Surface()
        for i, p in enumerate(pts):
            pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), srf)
            out[i] = pr.LowerDistance() if pr.NbPoints() else 1e9
    else:
        for i, p in enumerate(pts):
            out[i] = abs(surf.Distance(gp_Pnt(*p)))
    return out


def probes(A):
    return np.concatenate([A.mean(1, keepdims=True),
                           (A + np.roll(A, -1, axis=1)) * 0.5], axis=1)


for spec in SPEC.split(","):
    parts = spec.split("@")
    sag, tol = parts[0], parts[1] if len(parts) > 1 else "1.0"
    ang, mm = parts[2] if len(parts) > 2 else "0.5", parts[3] if len(parts) > 3 else "6.0"
    C._TRIM_SAG = float(sag)
    C._TRIM_ANG = float(ang)
    os.environ["FB_TRIM_TOL"] = tol
    os.environ["FB_TRIM_MM"] = mm
    rows = []
    for i, (surf, bounds, rev, loops, sides) in enumerate(faces):
        if sides:
            p, t, n = C._grid_mesh(surf, bounds, rev, sides, samples)
        elif sides is None:
            p, t, n = C._trim_mesh(surf, bounds, rev, loops, samples)
        else:
            p, t, n = C._plane_mesh(surf, rev, loops, samples)[:3]
        A = np.asarray(p, float)[np.asarray(t)]
        area = 0.5 * np.linalg.norm(np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]), axis=1)
        d = gap(surf, probes(A).reshape(-1, 3)).reshape(len(t), -1)
        rows.append((i + 1, len(t), d.max(1), area))

    per = np.concatenate([r[2] for r in rows])
    area = np.concatenate([r[3] for r in rows])
    trim = [r for r in rows if r[1] >= 50]
    print("sag %-4s tol %-4s ang %-4s | tris %5d  area %.2f  p50 %.3f p90 %.3f p99 %.3f max %.3f"
          % (sag, tol, ang, len(per), area.sum() / 1e6,
             *np.percentile(per, [50, 90, 99, 100])))
    print("   " + "  ".join("%d:%d/%.2f/%.2f" % (r[0], r[1], float(np.percentile(r[2], 50)),
                                                 float(r[2].max())) for r in trim))
