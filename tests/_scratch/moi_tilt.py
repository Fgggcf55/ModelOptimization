"""Facet tilt per face, ours and MoI's, side by side.

    python tests/_scratch/moi_tilt.py [def] [face ...]

Distance is only half the story: a long thin cell on a twisted strip can sit on
the surface and still read 25 deg because its plane is a chord across the twist.
That number, not the distance, is what a viewer sees as banding.  Both sides are
graded the same way: the triangle's plane against the normals its corners carry,
taken from the face at each corner's own (u, v).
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
from OCP.gp import gp_Pnt, gp_Vec

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
WANT = [int(x) for x in sys.argv[2:]] or [12, 13, 14, 11, 22, 15]
MOI = "D:/moi_capture/_oracle/hull4_moi.obj"


def corner_normals(surf, pts):
    """Unit normal of the face at each point, via the point's own (u, v)."""
    srf = surf.Surface().Surface()
    out = np.zeros((len(pts), 3))
    for i, p in enumerate(pts):
        pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*map(float, p)), srf)
        if not pr.NbPoints():
            continue
        u, v = pr.LowerDistanceParameters()
        point, du, dv = gp_Pnt(), gp_Vec(), gp_Vec()
        surf.D1(u, v, point, du, dv)
        n = np.cross(du.Coord(), dv.Coord())
        out[i] = n / max(np.linalg.norm(n), 1e-30)
    return out


def tilt(surf, A):
    flat = np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0])
    flat /= np.maximum(np.linalg.norm(flat, axis=1, keepdims=True), 1e-30)
    N = corner_normals(surf, A.reshape(-1, 3)).reshape(len(A), 3, 3)
    ref = N.mean(1)
    ref /= np.maximum(np.linalg.norm(ref, axis=1, keepdims=True), 1e-30)
    return np.degrees(np.arccos(np.clip(np.abs((flat * ref).sum(1)), -1, 1)))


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

    print("%4s %6s %6s | tilt p50 / p90 / max (deg)" % ("face", "ours", "MoI"))
    for fi in WANT:
        surf, bounds, rev, loops, sides = faces[fi - 1]
        if sides:
            p, t, n = C._grid_mesh(surf, bounds, rev, sides, samples)
        elif sides is None:
            p, t, n = C._trim_mesh(surf, bounds, rev, loops, samples)
        else:
            p, t, n = C._plane_mesh(surf, rev, loops, samples)[:3]
        A = np.asarray(p, float)[np.asarray(t)]
        ours = tilt(surf, A)
        pick = np.flatnonzero(where == fi - 1)
        theirs = tilt(surf, V[tris[pick]]) if len(pick) else np.array([np.nan])
        fmt = lambda a: " ".join("%6.2f" % v for v in np.percentile(a, [50, 90, 100]))
        print("%4d %6d %6d | ours %s" % (fi, len(t), len(pick), fmt(ours)))
        print("%4s %6s %6s | MoI  %s" % ("", "", "", fmt(theirs)))


main()
