"""Plot one planar layer of an OBJ/FBX in 2D so the cell layout can be read.

Usage: plane_plot.py <model> <out.png> [crop_centre_u crop_centre_v crop_size]
"""
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[2] / 'app'))

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF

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


def main():
    model, out = sys.argv[1], sys.argv[2]
    verts, faces = read(model)
    axis = int(np.argmin(verts.max(0) - verts.min(0)))
    other = [i for i in range(3) if i != axis]

    recs = []
    for poly in faces:
        pts = verts[poly]
        n = newell(pts)
        nn = np.linalg.norm(n)
        if nn == 0:
            continue
        n = n / nn
        if abs(n[axis]) < 0.9:
            continue
        level = round(float(pts[:, axis].mean()), 3)
        recs.append((level, poly, abs(nn) / 2, n[axis] > 0))
    if not recs:
        raise SystemExit('no planar layer found')
    levels = sorted({r[0] for r in recs})
    print('planar levels', levels)
    for lv in levels:
        sel = [r for r in recs if r[0] == lv]
        total = sum(r[2] for r in sel)
        up = sum(1 for r in sel if r[3])
        print('  level %.3f  faces %d  area %.1f mm2  up %d'
              % (lv, len(sel), total * 1e6, up))

    # largest-area level
    import os
    want = os.environ.get('FB_LEVEL')
    if want:
        best = min(levels, key=lambda lv: abs(lv - float(want)))
    else:
        best = max(levels, key=lambda lv: sum(r[2] for r in recs if r[0] == lv))
    sel = [r for r in recs if r[0] == best]
    print('plotting level %.3f with %d faces' % (best, len(sel)))

    uv = verts[:, other]  # OBJ/FBX already in mm
    lo, hi = uv.min(0), uv.max(0)
    centre = (lo + hi) * 0.5
    half = float(np.max(hi - lo)) * 0.5
    if len(sys.argv) > 3:
        centre = np.array([float(sys.argv[3]), float(sys.argv[4])])
        half = float(sys.argv[5])

    size = 1500
    img = QImage(size, size, QImage.Format_RGB32)
    img.fill(QColor('#101317'))
    painter = QPainter(img)
    painter.setRenderHint(QPainter.Antialiasing, True)

    def project(p):
        return QPointF(
            (p[0] - centre[0] + half) / (2 * half) * size,
            size - (p[1] - centre[1] + half) / (2 * half) * size,
        )

    edges = {}
    for _, poly, _, _ in sel:
        for i in range(len(poly)):
            a, b = poly[i], poly[(i + 1) % len(poly)]
            key = (min(a, b), max(a, b))
            edges[key] = None
    print('unique edges', len(edges))

    painter.setPen(QPen(QColor('#9fb0c6'), 1.4))
    for a, b in edges:
        painter.drawLine(project(uv[a]), project(uv[b]))

    # highlight vertices that are shared by 3+ of these faces' edges
    degree = {}
    for a, b in edges:
        degree[a] = degree.get(a, 0) + 1
        degree[b] = degree.get(b, 0) + 1
    painter.setPen(QPen(QColor('#e0b25c'), 2.4))
    for v, d in degree.items():
        if d >= 3:
            painter.drawPoint(project(uv[v]))
    painter.end()
    img.save(out)
    print('wrote', out)


main()
