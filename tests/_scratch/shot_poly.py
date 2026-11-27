"""Scratch: identical wireframe shots for an OBJ (MoI) and our FBX, so wiring can be compared."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[2] / 'app'))

import numpy as np
from PySide6.QtGui import QGuiApplication, QImage, QPainter, QPen, QColor
from PySide6.QtCore import QPointF

from render_results import FBX, fbx_edges

src = Path(sys.argv[1])
out = Path(sys.argv[2])
yaw = float(sys.argv[3]) if len(sys.argv) > 3 else -0.75
pitch = float(sys.argv[4]) if len(sys.argv) > 4 else 1.45
width = int(sys.argv[5]) if len(sys.argv) > 5 else 1400
height = int(sys.argv[6]) if len(sys.argv) > 6 else 900
zoom = float(sys.argv[7]) if len(sys.argv) > 7 else 1.0
at_u = float(sys.argv[8]) if len(sys.argv) > 8 else 0.5
at_v = float(sys.argv[9]) if len(sys.argv) > 9 else 0.5


def obj_edges(path):
    verts, segments = [], []
    for line in open(path, encoding='utf-8', errors='ignore'):
        if line.startswith('v '):
            verts.append([float(x) for x in line.split()[1:4]])
        elif line.startswith('f '):
            idx = [int(t.split('/')[0]) - 1 for t in line.split()[1:]]
            for a, b in zip(idx, idx[1:] + idx[:1]):
                segments.append((a, b))
    v = np.asarray(verts)
    return v, np.asarray(segments)


if src.suffix.lower() == '.obj':
    points, segments = obj_edges(src)
    a = points[segments[:, 0]]
    b = points[segments[:, 1]]
else:
    edges = np.asarray(fbx_edges(FBX(src)), dtype=float).reshape(-1, 2, 3)
    a, b = edges[:, 0, :], edges[:, 1, :]
    points = np.vstack((a, b))

right = np.array([np.cos(yaw), np.sin(yaw), 0.0])
up = np.array([-np.sin(yaw) * np.sin(pitch), np.cos(yaw) * np.sin(pitch), np.cos(pitch)])
back = np.cross(right, up)
mid = (points.min(0) + points.max(0)) / 2

proj = np.column_stack(((points - mid) @ right, (points - mid) @ up))
lo, hi = proj.min(0), proj.max(0)
scale = zoom * 0.88 * min(width / max(1e-9, hi[0] - lo[0]), height / max(1e-9, hi[1] - lo[1]))
if at_u < 0:
    # Auto: centre on the busiest wiring region so both files frame the same feature.
    mids = ((a + b) / 2 - mid)
    u = (mids @ right - lo[0]) / max(1e-9, hi[0] - lo[0])
    w = (mids @ up - lo[1]) / max(1e-9, hi[1] - lo[1])
    hist, _, _ = np.histogram2d(u, w, bins=24, range=[[0, 1], [0, 1]])
    i, j = np.unravel_index(np.argmax(hist), hist.shape)
    offset = lo + (hi - lo) * np.array([(i + 0.5) / 24, (j + 0.5) / 24])
else:
    offset = lo + (hi - lo) * np.array([at_u, at_v])

app = QGuiApplication.instance() or QGuiApplication([])
image = QImage(width, height, QImage.Format_RGB888)
image.fill(QColor(248, 249, 250))
painter = QPainter(image)
painter.setRenderHint(QPainter.Antialiasing)
pen = QPen(QColor(32, 38, 46))
pen.setWidthF(0.9)
pen.setCosmetic(True)
painter.setPen(pen)


def screen(pts):
    p = np.column_stack(((pts - mid) @ right, (pts - mid) @ up)) - offset
    return [QPointF(width / 2 + x * scale, height / 2 - y * scale) for x, y in p]


# Painter's algorithm on mean depth keeps nearer wiring on top.
depth = ((a + b) / 2 - mid) @ back
for i in np.argsort(depth):
    painter.drawLine(screen(a[i:i + 1])[0], screen(b[i:i + 1])[0])
painter.end()
image.save(str(out))
print('edges', len(a), 'scale %.3f' % scale, 'saved', out)
