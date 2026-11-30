"""Scratch: print the vertex sequence of every face on one plane, in plane UV.

    moi_face_rings.py <ref.obj> <axis> <level> <tol> <u0> <v0> [axis_u] [axis_v]

The paving rule is not something to guess: it is written in the faces MoI emits.
Print each ring's points in order so the shape (band, C around an opening, corner)
can be read directly.
"""
import sys

import numpy as np

path, axis, level, tol = sys.argv[1], int(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4])
u0, v0 = float(sys.argv[5]), float(sys.argv[6])
others = [a for a in range(3) if a != axis]
if len(sys.argv) > 8:
    others = [int(sys.argv[7]), int(sys.argv[8])]

verts, faces = [], []
for line in open(path, encoding='utf-8', errors='ignore'):
    if line.startswith('v '):
        verts.append([float(x) for x in line.split()[1:4]])
    elif line.startswith('f '):
        faces.append([int(t.split('/')[0]) - 1 for t in line.split()[1:]])
v = np.asarray(verts)

rings = []
for f in faces:
    p = v[f]
    if len(f) < 3 or float(np.abs(p[:, axis] - level).max()) > tol:
        continue
    q = np.column_stack([p[:, others[0]] - u0, p[:, others[1]] - v0])
    area = 0.5 * abs(float(np.dot(q[:, 0], np.roll(q[:, 1], -1))
                           - np.dot(q[:, 1], np.roll(q[:, 0], -1))))
    if area < 1e-6:
        continue
    rings.append((area, q))

rings.sort(key=lambda r: -r[0])
print('faces', len(rings))
for k, (area, q) in enumerate(rings):
    print('\n--- face %d  area %.1f  verts %d  u %.1f..%.1f  v %.1f..%.1f'
          % (k, area, len(q), q[:, 0].min(), q[:, 0].max(), q[:, 1].min(), q[:, 1].max()))
    step = max(1, len(q) // 18)
    shown = ['%.1f,%.1f' % (q[i, 0], q[i, 1]) for i in range(0, len(q), step)]
    print('   ' + '  '.join(shown))
    if (len(q) - 1) % step:
        print('   ...  %.1f,%.1f' % (q[-1, 0], q[-1, 1]))
