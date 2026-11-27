"""Histogram the polygon sizes on each planar layer facing +Y."""
import sys
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[2] / 'app'))
from fbx_tools import FBX


def read(path):
    p = Path(path)
    if p.suffix.lower() == '.obj':
        verts, faces = [], []
        for line in open(p, encoding='utf-8', errors='ignore'):
            if line.startswith('v '):
                verts.append([float(x) for x in line.split()[1:4]])
            elif line.startswith('f '):
                faces.append([int(t.split('/')[0]) - 1 for t in line.split()[1:]])
        return np.asarray(verts), faces
    f = FBX(p)
    verts, faces, base = [], [], 0
    for geo, polys in zip(f.geometry(), f.polygons()):
        v = np.asarray(geo.first('Vertices').props[0], dtype=float).reshape(-1, 3)
        verts.append(v)
        faces.extend([[base + int(i) for i in poly] for poly in polys])
        base += len(v)
    return np.vstack(verts), faces


def newell(points):
    return np.cross(points, np.roll(points, -1, axis=0)).sum(axis=0)


verts, faces = read(sys.argv[1])
lo, hi = verts.min(0), verts.max(0)
span = hi - lo
axis = int(np.argmin(span))  # plate thickness direction
print('file', sys.argv[1])
print('verts', len(verts), 'faces', len(faces), 'span', np.round(span, 3), 'thickness axis', 'XYZ'[axis])
rows = []
for poly in faces:
    pts = verts[poly]
    n = newell(pts)
    nn = np.linalg.norm(n)
    if nn == 0:
        continue
    n = n / nn
    rows.append((len(poly), nn / 2, pts[:, axis].mean(), n))
sizes = np.array([r[0] for r in rows])
areas = np.array([r[1] for r in rows])
ys = np.array([r[2] for r in rows])
ny = np.array([abs(r[3][axis]) for r in rows])
sel = ny > 0.9
print('faces with |ny|>0.9:', int(sel.sum()))
levels = np.round(ys[sel], 4)
scaled = ~np.isclose(span[axis], span[axis] / 1000 * 1000)  # placeholder
for level in np.unique(levels):
    if np.sum(levels == level) < 3:
        continue
    s = sel & (np.abs(np.round(ys, 4) - level) < 1e-4)
    print('  y=%9.4f  faces=%4d  tri=%4d quad=%4d ngon=%4d  max=%3d  area=%10.1f'
          % (level, s.sum(), (sizes[s] == 3).sum(), (sizes[s] == 4).sum(),
             (sizes[s] > 4).sum(), sizes[s].max(), areas[s].sum() * (1e6 if span.max() < 1 else 1)))
sg = sizes[sizes > 4]
if len(sg):
    vals, cnt = np.unique(sg, return_counts=True)
    print('ngon histogram', list(zip(vals.tolist(), cnt.tolist())))
