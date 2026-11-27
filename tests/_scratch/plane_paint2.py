"""Paint each face of one planar layer in its own colour.

Reading the partition out of vertex lists is error prone; a flat colour map shows
immediately which region each face covers and where the cut lines run.
"""

import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[2] / 'app'))

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF

from wire_diff import read, weld


def main():
    model, out = sys.argv[1], sys.argv[2]
    axis = int(sys.argv[3]) if len(sys.argv) > 3 else 1
    level = float(sys.argv[4]) if len(sys.argv) > 4 else 0.0
    centre = (float(sys.argv[5]), float(sys.argv[6])) if len(sys.argv) > 6 else None
    half = float(sys.argv[7]) if len(sys.argv) > 7 else None

    verts, faces = read(model)
    if Path(model).suffix.lower() == '.fbx' and np.ptp(verts[:, axis]) < 50:
        verts = verts * 1000.0
        verts = verts[:, [0, 2, 1]] * np.array([1.0, 1.0, -1.0])
    verts, faces = weld(verts, faces)
    other = [i for i in range(3) if i != axis]

    recs = []
    for index, face in enumerate(faces):
        pts = verts[face]
        n = np.cross(pts, np.roll(pts, -1, axis=0)).sum(axis=0)
        norm = np.linalg.norm(n)
        if norm == 0:
            continue
        if abs(n[axis] / norm) < 0.95:
            continue
        if abs(pts[:, axis].mean() - level) > 0.05:
            continue
        recs.append((index, pts[:, other]))
    print('faces on level', len(recs))

    uv = verts[:, other]
    if centre is None:
        lo, hi = uv.min(0), uv.max(0)
        centre = (lo + hi) * 0.5
        half = float(np.max(hi - lo)) * 0.5
    print('window centre', centre, 'half', half)

    size = 1600
    img = QImage(size, size, QImage.Format_RGB32)
    img.fill(QColor('#0d1117'))
    painter = QPainter(img)
    painter.setRenderHint(QPainter.Antialiasing, True)

    def project(p):
        x = (p[0] - centre[0] + half) / (2 * half) * size
        y = size - (p[1] - centre[1] + half) / (2 * half) * size
        return QPointF(x, y)

    rng = np.random.default_rng(7)
    for index, xy in recs:
        hue = int(rng.integers(0, 360))
        color = QColor.fromHsv(hue, 150, 190)
        poly = QPolygonF([project(p) for p in xy])
        painter.setBrush(color)
        painter.setPen(QPen(QColor('#12161c'), 1.0))
        painter.drawPolygon(poly)

    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(QColor('#ffffff'), 1.2))
    for index, xy in recs:
        painter.drawPolygon(QPolygonF([project(p) for p in xy]))
    painter.end()
    img.save(out)
    print('wrote', out)


if __name__ == "__main__":
    main()
