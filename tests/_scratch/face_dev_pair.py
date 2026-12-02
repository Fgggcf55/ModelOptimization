"""The same face graded twice: our triangles and MoI's polygons, both by distance.

    python tests/_scratch/face_dev_pair.py [def] [face ...]

The part-wide numbers already beat MoI on p90/p99/max, so what is left is a
per-face question: face 23 reads 39.5 mm for us, and if MoI reads the same on
that face then the chord is the geometry's, not the tessellation's.  MoI's
polygons are fanned the way a GLB would fan them and bound to a face by the
worst-vertex rule cached in ``_out/moi_owner.json``.
"""
import json
import sys

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.gp import gp_Pnt

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
WANT = [int(x) for x in sys.argv[2:]] or [23, 26, 27, 28]
MOI = "D:/moi_capture/_oracle/hull4_moi.obj"


def gap(surf, pts):
    out = np.empty(len(pts))
    if isinstance(surf, BRepAdaptor_Surface):
        srf = surf.Surface().Surface()
        for i, p in enumerate(pts):
            pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*map(float, p)), srf)
            out[i] = pr.LowerDistance() if pr.NbPoints() else 1e9
    else:
        # a plane: the analytic surface answers directly
        for i, p in enumerate(pts):
            out[i] = abs(surf.Distance(gp_Pnt(*map(float, p))))
    return out


def probes(A):
    return np.concatenate(
        [A.mean(1, keepdims=True), (A + np.roll(A, -1, axis=1)) * 0.5], axis=1
    )


def grade(surf, A):
    d = gap(surf, probes(A).reshape(-1, 3)).reshape(len(A), -1)
    return d.max(1)


def main():
    doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
    shape = XCAFDoc_ShapeTool.GetShape_s(label)
    faces, edges = C._faces(shape, tolerant=True)
    counts, _ = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})
    samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}

    V, F = [], []
    for line in open(MOI, encoding="utf-8", errors="ignore"):
        if line.startswith("v "):
            V.append([float(x) for x in line.split()[1:4]])
        elif line.startswith("f "):
            F.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
    V = np.array(V)
    V = np.stack([V[:, 0], -V[:, 2], V[:, 1]], axis=1)
    owner = np.array(json.loads(
        Path("tests/_scratch/_out/moi_owner.json").read_text())["owner"])

    tris, where = [], []
    for i, f in enumerate(F):
        if owner[i] < 0:
            continue
        for k in range(1, len(f) - 1):
            tris.append((f[0], f[k], f[k + 1]))
            where.append(int(owner[i]))
    tris, where = np.array(tris), np.array(where)

    print("%4s %6s %6s | %s" % ("face", "ours", "MoI", "p50 / p90 / p99 / max (mm)"))
    for fi in WANT:
        surf, bounds, rev, loops, sides = faces[fi - 1]
        if sides:
            p, t, n = C._grid_mesh(surf, bounds, rev, sides, samples)
        elif sides is None:
            p, t, n = C._trim_mesh(surf, bounds, rev, loops, samples)
        else:
            p, t, n = C._plane_mesh(surf, rev, loops, samples)[:3]
        p = np.asarray(p, float)
        A = p[np.asarray(t)]
        ours = grade(surf, A)
        pick = np.flatnonzero(where == fi - 1)
        theirs = grade(surf, V[tris[pick]]) if len(pick) else np.array([np.nan])
        fmt = lambda a: " ".join("%6.2f" % v for v in np.percentile(a, [50, 90, 99, 100]))
        print("%4d %6d %6d | ours %s" % (fi, len(t), len(pick), fmt(ours)))
        print("%4s %6s %6s | MoI  %s" % ("", "", "", fmt(theirs)))

    # Part totals, so a change on one face cannot hide in the others.
    allp, allm = [], []
    for i, (surf, bounds, rev, loops, sides) in enumerate(faces):
        if sides:
            p, t, n = C._grid_mesh(surf, bounds, rev, sides, samples)
        elif sides is None:
            p, t, n = C._trim_mesh(surf, bounds, rev, loops, samples)
        else:
            p, t, n = C._plane_mesh(surf, rev, loops, samples)[:3]
        allp.append(grade(surf, np.asarray(p, float)[np.asarray(t)]))
        pick = np.flatnonzero(where == i)
        if len(pick):
            allm.append(grade(surf, V[tris[pick]]))
    p, m = np.concatenate(allp), np.concatenate(allm)
    print("\npart ours %s" % " ".join("%6.2f" % v for v in np.percentile(p, [50, 90, 99, 100])))
    print("part MoI  %s" % " ".join("%6.2f" % v for v in np.percentile(m, [50, 90, 99, 100])))


if __name__ == "__main__":
    main()
