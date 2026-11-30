"""Scratch: group the MoI reference's faces by plane and describe each group.

    moi_planes.py <ref.obj>

The paving question is "how coarse are the faces MoI writes on one plane", so
list every plane with more than a few faces, and for each one print the face
count, the vertex-count histogram, and the bounding box of the union.
"""
import sys
from collections import Counter

import numpy as np

path = sys.argv[1]
verts, faces = [], []
for line in open(path, encoding='utf-8', errors='ignore'):
    if line.startswith('v '):
        verts.append([float(x) for x in line.split()[1:4]])
    elif line.startswith('f '):
        faces.append([int(t.split('/')[0]) - 1 for t in line.split()[1:]])
v = np.asarray(verts)

groups = {}
order = []
for f in faces:
    p = v[f]
    n = np.cross(p[1] - p[0], p[2] - p[0])
    norm = np.linalg.norm(n)
    if norm <= 1e-12:
        continue
    n = n / norm
    key = (round(float(n[0]), 2), round(float(n[1]), 2), round(float(n[2]), 2),
           round(float(np.dot(n, p.mean(0))), 1))
    if key not in groups:
        groups[key] = []
        order.append(key)
    groups[key].append(f)

rows = []
for key in order:
    fl = groups[key]
    pts = np.vstack([v[f] for f in fl])
    rows.append((len(fl), key, np.ptp(pts, axis=0), pts.min(0),
                 Counter(len(f) for f in fl)))

rows.sort(key=lambda r: -r[0])
print('planes with faces:', len(rows))
for count, key, ptp, low, hist in rows[:12]:
    print('\nnormal %s  offset %8.1f  faces %5d  bbox %s  min %s'
          % (np.round(key[:3], 2), key[3], count, np.round(ptp, 1), np.round(low, 1)))
    print('   verts/face', hist.most_common(8))
