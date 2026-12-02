"""MoI per-face cell shape: how many cells, and how big is each one in 3D.

The per-face STEP export gives one OBJ object per face, so each face's cells can
be measured on their own.  Every grid face comes out a strip, and knowing the
real 3D size of a cell in each direction is what says whether MoI divides the
long way or the short way.
"""
import sys
from collections import OrderedDict

import numpy as np

PATH = sys.argv[1] if len(sys.argv) > 1 else "D:/moi_capture/_oracle/hull4_faces_moi.obj"

verts = []
objects = OrderedDict()
current = None
for line in open(PATH, encoding="utf-8", errors="ignore"):
    if line.startswith("v "):
        verts.append([float(x) for x in line.split()[1:4]])
        objects[current or ""].append(None) if False else None
    elif line.startswith("o "):
        current = line.split(None, 1)[1].strip()
        objects.setdefault(current, [])
    elif line.startswith("f "):
        objects[current].append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
verts = np.asarray(verts) / 1000.0


def index(name):
    tail = name.rsplit("_", 1)[-1]
    return int(tail) if tail.isdigit() else 0


rows = []
for name, faces in objects.items():
    ticks = [f for f in faces if f is not None]
    if not ticks:
        continue
    idx = index(name)
    ids = np.unique(np.concatenate(ticks))
    pts = verts[ids]
    extent = float(np.linalg.norm(np.ptp(pts, axis=0)))
    short, long_ = [], []
    for poly in ticks:
        ring = verts[poly]
        edges = np.linalg.norm(np.diff(np.vstack([ring, ring[:1]]), axis=0), axis=1)
        edges = np.sort(edges)
        short.append(edges[: max(1, len(edges) // 2)].mean())
        long_.append(edges[max(1, len(edges) // 2) :].mean())
    rows.append((idx, len(ticks), len(ids), float(np.median(short)) * 1000,
                 float(np.median(long_)) * 1000, extent))

rows.sort()
print("%4s %6s %6s %8s %8s %8s %8s" % ("face", "polys", "verts", "short", "long", "extent", "want"))
for idx, polys, nv, s, l, ext in rows:
    print("%4d %6d %6d %8.1f %8.1f %8.1f %8.0f" % (idx, polys, nv, s, l, ext, polys * l * 1000))
