"""Would swapping a face's two cell counts fix its facets?"""
import sys
sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np
from pathlib import Path

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
ident, angle = int(sys.argv[1]), float(sys.argv[2])
want = [int(x) for x in sys.argv[3].split(",")]
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % ident))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, _ = C._grid_counts(faces, edges, (angle, 0.0, 35.0), 480000, {})
samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}


def dev(pos, tri, nrm):
    A, B, D = pos[tri[:, 0]], pos[tri[:, 1]], pos[tri[:, 2]]
    cross_ = np.cross(B - A, D - A)
    area = np.linalg.norm(cross_, axis=1) / 2
    fn = cross_ / np.maximum(np.linalg.norm(cross_, axis=1, keepdims=True), 1e-15)
    vn = nrm[tri].sum(1)
    vn /= np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-15)
    a = np.degrees(np.arccos(np.clip(np.abs((fn * vn).sum(1)), -1, 1)))
    return np.percentile(a, [50, 90, 100]), area.sum(), a


print("%4s %10s %10s %8s %8s %8s" % ("face", "cells", "area mm2", "p50", "p90", "max"))
for i, (surf, bounds, reverse, loops, sides) in enumerate(faces):
    if not sides or (i + 1) not in want:
        continue
    for label_, (nu, nv) in (("as is", (sides[2]["cells"], sides[0]["cells"])),
                             ("swapped", (sides[0]["cells"], sides[2]["cells"]))):
        trial = {k: dict(v) for k, v in sides.items()}
        trial[2]["cells"], trial[0]["cells"] = nu, nv
        try:
            pos, tri, nrm = C._grid_mesh(surf, bounds, reverse, trial, samples)
        except Exception as exc:
            print("%4d %10s  %s" % (i + 1, label_, exc))
            continue
        p, area, _ = dev(pos, tri, nrm)
        print("%4d %10s %10.0f %8.1f %8.1f %8.1f" % (i + 1, label_, area, *p))
