"""Scratch: read the MoI OBJ face by face and print the cell grid.

    moi_cellmap.py <ref.obj> [level]

Every face is reduced to its bounding box in the plane that holds the biggest
face, so the pattern MoI actually paves with (line positions, cell sizes, vertex
counts) can be read off instead of guessed.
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
print('verts', len(v), 'faces', len(faces), 'verts/face', Counter(len(f) for f in faces).most_common(6))

best = None
for i, f in enumerate(faces):
    if len(f) < 3:
        continue
    p = v[f]
    n = np.cross(p[1] - p[0], p[2] - p[0])
    norm = np.linalg.norm(n)
    if norm <= 1e-12:
        continue
    box = float(np.ptp(p, axis=0).prod())
    if best is None or box > best[0]:
        best = (box, i, n / norm, p.mean(0))
area, idx, normal, centre = best
print('biggest face %d: verts %d normal %s centre %s' % (idx, len(faces[idx]), np.round(normal, 3), np.round(centre, 2)))

axis = int(np.argmax(np.abs(normal)))
others = [a for a in range(3) if a != axis]
level = centre[axis]
cells = []
for f in faces:
    p = v[f]
    if len(f) < 3:
        continue
    n = np.cross(p[1] - p[0], p[2] - p[0])
    norm = np.linalg.norm(n)
    if norm <= 1e-12:
        continue
    if abs(n[axis] / norm) < 0.98:
        continue
    if abs(float(p[:, axis].mean()) - level) > 0.05:
        continue
    q = p[:, others]
    cells.append((float(q[:, 0].min()), float(q[:, 0].max()),
                  float(q[:, 1].min()), float(q[:, 1].max()), len(f)))
print('coplanar faces', len(cells))

cells.sort(key=lambda c: (-c[2], c[0]))
print('%8s %8s %8s %8s %5s %6s %6s' % ('u0', 'u1', 'v0', 'v1', 'n', 'du', 'dv'))
for c in cells[:120]:
    print('%8.2f %8.2f %8.2f %8.2f %5d %6.2f %6.2f'
          % (c[0], c[1], c[2], c[3], c[4], c[1] - c[0], c[3] - c[2]))

us = np.unique(np.round([c[0] for c in cells] + [c[1] for c in cells], 2))
vs = np.unique(np.round([c[2] for c in cells] + [c[3] for c in cells], 2))
print('u lines', len(us), np.round(np.diff(us), 2)[:30])
print('v lines', len(vs), np.round(np.diff(vs), 2)[:30])
