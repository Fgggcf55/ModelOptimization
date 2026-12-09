"""How far the triangles actually sit from the CAD surface, ours and MoI's.

    python tests/_scratch/deviation.py [def] [angle]

The facet-tilt metric punishes a long thin triangle whose three corners are all
on the surface: its plane is a chord across a short, tightly curved span, so it
reads 15 deg while nothing about the shape is 15 deg wrong.  What a tessellation
is actually graded on is distance, so this samples each triangle inside (centroid
and the three edge midpoints) and measures how far those points land from the
face they belong to.  MoI's polygons are fanned the way a GLB would fan them and
graded the same way, with the polygon-to-face binding cached by moi_per_face.py.
"""
import json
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
# The 12-degree pair is the default so every earlier command still means what it
# meant.  A second slider stop is graded against its own export, which needs its
# own owner cache -- polygon i of the 30-degree file is not polygon i of the 12.
def _ref(name):
    """Reference export wherever this checkout keeps it: repo copy first."""
    for base in ("tests/_oracle", "D:/moi_capture/_oracle", "tests/_scratch/_out"):
        path = Path(base) / name
        if path.exists():
            return str(path)
    return str(Path("tests/_oracle") / name)


MOI_OBJ = os.environ.get("FB_MOI_OBJ") or _ref("hull4_moi.obj")
MOI_OWNER = os.environ.get("FB_MOI_OWNER") or _ref("moi_owner.json")
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
extras = {}
counts, est = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, extras)
samples = {k: C._edge_samples(edges.FindKey(k), n, extras.get(k)) for k, n in counts.items()}


def gap(surf, pts):
    out = np.empty(len(pts))
    for i, p in enumerate(pts):
        if isinstance(surf, BRepAdaptor_Surface):
            pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), surf.Surface().Surface())
            out[i] = pr.LowerDistance() if pr.NbPoints() else 1e9
        else:
            out[i] = abs(surf.Distance(gp_Pnt(*p)))
    return out


def wpct(value, weight, q):
    """Percentile weighted by area: the deviation the *surface* carries.

    The plain percentile counts triangles, so a mesher that starves a big flat
    panel and floods a small curved one reads low no matter how the panel looks.
    A cell's error covers its own area, which is what a viewer sees.
    """
    order = np.argsort(value)
    v = np.asarray(value)[order]
    c = np.cumsum(np.asarray(weight)[order])
    return float(np.interp(q / 100.0 * c[-1], c, v))


def probes(A):
    """Centroid plus the three edge midpoints: inside the triangle, not just corners."""
    return np.concatenate([A.mean(1, keepdims=True),
                           (A + np.roll(A, -1, axis=1)) * 0.5], axis=1)


print("%4s %-6s %6s %8s %8s %8s %8s"
      % ("face", "kind", "tris", "p50 mm", "p90 mm", "p99 mm", "max mm"))
rows = []
for i, (surf, bounds, rev, loops, sides) in enumerate(faces):
    if sides:
        p, t, n = C._grid_mesh(surf, bounds, rev, sides, samples)
        kind = "%dx%d" % (sides[2]["cells"], sides[0]["cells"])
    elif sides is None:
        p, t, n = C._trim_mesh(surf, bounds, rev, loops, samples, ANGLE)
        kind = "trim"
    else:
        p, t, n = C._plane_mesh(surf, rev, loops, samples)[:3]
        kind = "plane"
    p = np.asarray(p, float)
    t = np.asarray(t)
    A = p[t]
    area = 0.5 * np.linalg.norm(np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]), axis=1)
    d = gap(surf, probes(A).reshape(-1, 3)).reshape(len(t), -1)
    per = d.max(1)
    rows.append((i + 1, kind, len(t), per, area))
    print("%4d %-6s %6d %8.3f %8.3f %8.3f %8.3f"
          % (i + 1, kind, len(t), *np.percentile(per, [50, 90, 99, 100])))

allp = np.concatenate([r[3] for r in rows])
alla = np.concatenate([r[4] for r in rows])
print("ours  tris %d  area %.2f m2" % (len(allp), alla.sum() / 1e6))
print("  p50 %.3f  p90 %.3f  p99 %.3f  max %.3f mm"
      % tuple(np.percentile(allp, [50, 90, 99, 100])))
print("  by area: p50 %.3f  p90 %.3f  p99 %.3f mm"
      % tuple(wpct(allp, alla, q) for q in (50, 90, 99)))
for lo in (0.1, 0.5, 1.0, 2.0):
    m = allp > lo
    print("  over %.1f mm: %4d tris  %5.1f%% of area"
          % (lo, m.sum(), 100 * alla[m].sum() / alla.sum()))

# --- MoI, graded the same way -------------------------------------------------
V, F = [], []
for line in open(MOI_OBJ, encoding="utf-8", errors="ignore"):
    if line.startswith("v "):
        V.append([float(x) for x in line.split()[1:4]])
    elif line.startswith("f "):
        F.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
V = np.array(V)
V = np.stack([V[:, 0], -V[:, 2], V[:, 1]], axis=1)
owner = np.array(json.loads(Path(MOI_OWNER).read_text())["owner"])

tris, where = [], []
for i, f in enumerate(F):
    if owner[i] < 0:
        continue
    for k in range(1, len(f) - 1):
        tris.append((f[0], f[k], f[k + 1]))
        where.append(owner[i])
tris = np.array(tris)
where = np.array(where)

per = np.empty(len(tris))
area = np.empty(len(tris))
order = np.argsort(where, kind="stable")
buckets = {}
for idx in order:
    buckets.setdefault(int(where[idx]), []).append(idx)
for k, idx in buckets.items():
    idx = np.array(idx)
    A = V[tris[idx]]
    area[idx] = 0.5 * np.linalg.norm(
        np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]), axis=1)
    d = gap(faces[k][0], probes(A).reshape(-1, 3)).reshape(len(idx), -1)
    per[idx] = d.max(1)

print("MoI   tris %d  area %.2f m2  (bound to %d faces)"
      % (len(per), area.sum() / 1e6, len(buckets)))
print("  p50 %.3f  p90 %.3f  p99 %.3f  max %.3f mm"
      % tuple(np.percentile(per, [50, 90, 99, 100])))
print("  by area: p50 %.3f  p90 %.3f  p99 %.3f mm"
      % tuple(wpct(per, area, q) for q in (50, 90, 99)))
for lo in (0.1, 0.5, 1.0, 2.0):
    m = per > lo
    print("  over %.1f mm: %4d tris  %5.1f%% of area"
          % (lo, m.sum(), 100 * area[m].sum() / area.sum()))
