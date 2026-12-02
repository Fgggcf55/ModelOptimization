"""Which grid faces hand back facets far from the surface they stand on."""
import sys
sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np
from pathlib import Path

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0

doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, estimate = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, {})
samples = {
    k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()
}

TOT = []
GRID = []
print("%4s %4s %4s %9s %6s %6s %6s %6s %6s" % (
    "face", "nu", "nv", "area m2", "p50", "p90", "p99", "max", "%area>10"))
for i, (surf, bounds, reverse, loops, sides) in enumerate(faces):
    try:
        if sides:
            pos, tri, nrm = C._grid_mesh(surf, bounds, reverse, sides, samples)
            kind = "grid"
        elif sides is None:
            pos, tri, nrm = C._trim_mesh(surf, bounds, reverse, loops, samples)
            kind = "trim"
        else:
            pos, tri, nrm = C._plane_mesh(surf, reverse, loops, samples)[:3]
            kind = "plane"
    except Exception as exc:
        print("%4d  skipped: %s" % (i, exc))
        continue
    A, B, D = pos[tri[:, 0]], pos[tri[:, 1]], pos[tri[:, 2]]
    cross = np.cross(B - A, D - A)
    area = np.linalg.norm(cross, axis=1) / 2
    fn = cross / np.maximum(np.linalg.norm(cross, axis=1, keepdims=True), 1e-15)
    vn = nrm[tri].sum(1)
    vn /= np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-15)
    ang = np.degrees(np.arccos(np.clip(np.abs((fn * vn).sum(1)), -1, 1)))
    TOT.append((ang, area))
    if kind == "grid":
        GRID.append((ang, area))
    p = np.percentile(ang, [50, 90, 99, 100])
    print("%4d %4s %4d %4d %9.3f %6.1f %6.1f %6.1f %6.1f %6.0f" % (
        i + 1, kind,
        sides[2]["cells"] if sides else -1, sides[0]["cells"] if sides else -1, area.sum(),
        p[0], p[1], p[2], p[3],
        100.0 * area[ang > 10].sum() / max(area.sum(), 1e-12)))

angs = np.concatenate([a for a, _ in TOT])
ars = np.concatenate([w for _, w in TOT])
order = np.argsort(angs)
c = np.cumsum(ars[order]) / ars.sum()
print("overall area %.3f m2  area-weighted p50 %.1f  p90 %.1f  p99 %.1f"
      % (ars.sum() / 1e6, angs[order][np.searchsorted(c, 0.5)],
         angs[order][np.searchsorted(c, 0.9)], angs[order][np.searchsorted(c, 0.99)]))
print("overall share of area above 10 deg: %.1f%%" % (100.0 * ars[angs > 10].sum() / ars.sum()))
g = np.concatenate([a for a, _ in GRID])
w = np.concatenate([x for _, x in GRID])
o = np.argsort(g)
cq = np.cumsum(w[o]) / w.sum()
print("grid faces only: area %.3f m2  area-weighted p50 %.1f  p90 %.1f  >10 deg %.1f%%"
      % (w.sum() / 1e6, g[o][np.searchsorted(cq, 0.5)], g[o][np.searchsorted(cq, 0.9)],
         100.0 * w[g > 10].sum() / w.sum()))
