"""Scratch: orthographic wireframe on an arbitrary pair of axes.

    flat_shot.py <file.obj> <out.png> <axis_u> <axis_v> [width] [height] [zoom]

Needed because a dumped planar face can sit in any plane, and shot_poly's
yaw/pitch pair cannot reach all of them.
"""
import sys
from pathlib import Path

import numpy as np
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPen

path = Path(sys.argv[1])
out = Path(sys.argv[2])
au, av = int(sys.argv[3]), int(sys.argv[4])
width = int(sys.argv[5]) if len(sys.argv) > 5 else 1500
height = int(sys.argv[6]) if len(sys.argv) > 6 else 700
zoom = float(sys.argv[7]) if len(sys.argv) > 7 else 1.0

verts, segments = [], []
for line in open(path, encoding='utf-8', errors='ignore'):
    if line.startswith('v '):
        verts.append([float(x) for x in line.split()[1:4]])
    elif line.startswith('f '):
        idx = [int(t.split('/')[0]) - 1 for t in line.split()[1:]]
        for a, b in zip(idx, idx[1:] + idx[:1]):
            segments.append((a, b))
v = np.asarray(verts)
seg = np.asarray(segments)
a, b = v[seg[:, 0]], v[seg[:, 1]]
p = np.column_stack([v[:, au], v[:, av]])
lo, hi = p.min(0), p.max(0)
scale = zoom * 0.94 * min(width / max(hi[0] - lo[0], 1e-9),
                          height / max(hi[1] - lo[1], 1e-9))
mid = (lo + hi) / 2

app = QGuiApplication.instance() or QGuiApplication([])
image = QImage(width, height, QImage.Format_RGB888)
image.fill(QColor(250, 250, 251))
painter = QPainter(image)
painter.setRenderHint(QPainter.Antialiasing)
pen = QPen(QColor(30, 36, 44))
pen.setWidthF(0.8)
pen.setCosmetic(True)
painter.setPen(pen)


def screen(pts):
    q = np.column_stack([pts[:, au], pts[:, av]]) - mid
    return [QPointF(width / 2 + x * scale, height / 2 - y * scale) for x, y in q]


for i in range(len(a)):
    painter.drawLine(screen(a[i:i + 1])[0], screen(b[i:i + 1])[0])
painter.end()
image.save(str(out))
print('edges', len(a), 'scale %.3f' % scale, 'saved', out)
