"""Scratch: draw the n-gons of one plane of the MoI reference, coloured apart.

    moi_plane_draw.py <ref.obj> <axis> <level> <out.png> [tol] [axis_u] [axis_v]

Every face lying on that plane is filled with its own colour and outlined, so
the way MoI splits a plane into faces can be seen at a glance.
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / 'app'))

import numpy as np
from PySide6.QtGui import QGuiApplication, QImage, QPainter, QPen, QColor, QPolygonF
from PySide6.QtCore import QPointF

path, axis, level, out = sys.argv[1], int(sys.argv[2]), float(sys.argv[3]), sys.argv[4]
tol = float(sys.argv[5]) if len(sys.argv) > 5 else 0.5
others = [a for a in range(3) if a != axis]
if len(sys.argv) > 7:
    others = [int(sys.argv[6]), int(sys.argv[7])]

verts, faces = [], []
for line in open(path, encoding='utf-8', errors='ignore'):
    if line.startswith('v '):
        verts.append([float(x) for x in line.split()[1:4]])
    elif line.startswith('f '):
        faces.append([int(t.split('/')[0]) - 1 for t in line.split()[1:]])
v = np.asarray(verts)

cells = []
for f in faces:
    p = v[f]
    if len(f) < 3 or float(np.abs(p[:, axis] - level).max()) > tol:
        continue
    q = p[:, others]
    area = 0.5 * float(np.dot(q[:, 0], np.roll(q[:, 1], -1))
                       - np.dot(q[:, 1], np.roll(q[:, 0], -1)))
    if abs(area) < 1e-6:
        continue
    cells.append((q, abs(area), len(f)))

print('faces on plane', axis, level, ':', len(cells))
lo = np.vstack([c[0] for c in cells]).min(0)
hi = np.vstack([c[0] for c in cells]).max(0)
span = hi - lo
scale = min(1600.0 / max(span[0], 1e-9), 900.0 / max(span[1], 1e-9))
w = int(span[0] * scale) + 40
h = int(span[1] * scale) + 40

app = QGuiApplication.instance() or QGuiApplication([])
img = QImage(w, h, QImage.Format_RGB32)
img.fill(QColor(250, 250, 250))
painter = QPainter(img)
painter.setRenderHint(QPainter.Antialiasing, True)
pen = QPen(QColor(20, 20, 20))
pen.setWidthF(1.2)
painter.setPen(pen)


def to_px(u, w_):
    return QPointF(10 + (u - lo[0]) * scale, h - 10 - (w_ - lo[1]) * scale)


cells.sort(key=lambda c: -c[1])
for k, (q, area, n) in enumerate(cells):
    rgb = QColor.fromHsvF(float(k) / max(len(cells), 1), 0.45, 0.92)
    painter.setBrush(rgb)
    poly = QPolygonF([to_px(pt[0], pt[1]) for pt in q])
    painter.drawPolygon(poly)
    print('%3d  area %9.1f  verts %4d  bbox %7.1f..%7.1f  %7.1f..%7.1f'
          % (k, area, n, q[:, 0].min(), q[:, 0].max(), q[:, 1].min(), q[:, 1].max()))
painter.end()
img.save(out)
print('wrote', out)
