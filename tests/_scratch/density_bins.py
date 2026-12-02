"""Where along the hull do we differ from MoI in triangle count?

Total count matching says nothing about *where*: a part can match at 0.94x and
still be twice too fine at the bow and twice too coarse amidships.  This bins
triangles by position along the longest axis and reports both the triangle count
and the surface area in each bin, so a density difference shows up as a bin
whose count ratio is far from its area ratio.
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from render11 import triangles, OUT  # noqa: E402

OURS = sys.argv[1] if len(sys.argv) > 1 else "now9c.glb"
BINS = int(sys.argv[2]) if len(sys.argv) > 2 else 10
MOI = Path("D:/moi_capture/_oracle/hull4_moi.obj")


def read_obj(path):
    verts, faces = [], []
    for line in open(path, encoding="utf-8", errors="ignore"):
        if line.startswith("v "):
            verts.append([float(x) for x in line.split()[1:4]])
        elif line.startswith("f "):
            faces.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
    verts = np.asarray(verts) / 1000.0
    # MoI exports this part with Y and Z swapped: (x, y, z) -> (x, z, -y).
    verts = np.column_stack([verts[:, 0], verts[:, 2], -verts[:, 1]])
    return verts, faces


def area(tris):
    return 0.5 * np.linalg.norm(
        np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]), axis=1
    )


def triangulate(verts, faces):
    out = []
    for f in faces:
        p = verts[f]
        for k in range(1, len(p) - 1):
            out.append([p[0], p[k], p[k + 1]])
    return np.asarray(out)


ours_p, ours_t = triangles(OUT / OURS)
ours = np.asarray([ours_p[t] for t in ours_t])
moi = triangulate(*read_obj(MOI))
print("ours %d tris  moi %d tris" % (len(ours), len(moi)))

axis = int(np.argmax(np.ptp(ours.reshape(-1, 3), axis=0)))
lo = min(ours.reshape(-1, 3)[:, axis].min(), moi.reshape(-1, 3)[:, axis].min())
hi = max(ours.reshape(-1, 3)[:, axis].max(), moi.reshape(-1, 3)[:, axis].max())
edges = np.linspace(lo, hi, BINS + 1)
print("axis %d  %.2f .. %.2f m  (%d bins)" % (axis, lo, hi, BINS))
print("%5s %8s %8s %7s %9s %9s %7s" % ("bin", "ours", "moi", "count", "area our", "area moi", "resid"))
tot_ratio = len(ours) / max(len(moi), 1)
rows = []
for k in range(BINS):
    a, b = edges[k], edges[k + 1]
    oc = ((ours[:, :, axis].mean(1) >= a) & (ours[:, :, axis].mean(1) < b))
    mc = ((moi[:, :, axis].mean(1) >= a) & (moi[:, :, axis].mean(1) < b))
    oa = area(ours[oc]).sum()
    ma = area(moi[mc]).sum()
    ratio = oc.sum() / max(mc.sum(), 1)
    # density per square metre, relative to the whole part
    od = oc.sum() / max(oa, 1e-9)
    md = mc.sum() / max(ma, 1e-9)
    rows.append((a, oc.sum(), mc.sum(), ratio, oa, ma, od / max(md, 1e-9)))
for a, oc, mc, ratio, oa, ma, rel in rows:
    print("%5.2f %8d %8d %6.2fx %9.2f %9.2f %7.2fx" % (a, oc, mc, ratio, oa, ma, rel))
print("\ncount ratio overall %.2fx; a rel density of 1.0 means the same triangles "
      "per square metre as MoI in that bin" % tot_ratio)
