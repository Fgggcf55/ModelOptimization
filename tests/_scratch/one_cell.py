"""Draw one MoI planar polygon on its own so its real shape can be read."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wire_diff import read, weld  # noqa: E402


def plane_faces(verts, faces, axis, level, tol=0.05):
    out = []
    for index, face in enumerate(faces):
        pts = verts[face]
        n = np.cross(pts[1] - pts[0], pts[2] - pts[0])
        norm = np.linalg.norm(n)
        if norm <= 1e-12:
            continue
        if abs(n[axis] / norm) < 0.98:
            continue
        if abs(float(pts[:, axis].mean()) - level) > tol:
            continue
        out.append(index)
    return out


def main():
    path, out = sys.argv[1], sys.argv[2]
    axis = 1
    level = float(sys.argv[3]) if len(sys.argv) > 3 else 626.344
    want = int(sys.argv[4]) if len(sys.argv) > 4 else -1
    other = [0, 2]

    verts, faces = read(path)
    if path.lower().endswith(".fbx"):
        verts = verts * 1000.0
        verts = verts[:, [0, 2, 1]] * np.array([1.0, 1.0, -1.0])
    verts, faces = weld(verts, faces)
    keep = plane_faces(verts, faces, axis, level)
    print("plane faces", len(keep))

    if want < 0:
        want = max(keep, key=lambda i: len(faces[i]))
    ring = verts[faces[want]][:, other]
    print("target face", want, "sides", len(ring))
    for idx, (a, b) in enumerate(ring):
        print("  %2d (%9.3f, %9.3f)" % (idx, a, b))

    lo = ring.min(axis=0) - 2.0
    hi = ring.max(axis=0) + 2.0
    span = float(max(hi - lo))
    size = 1100
    scale = size / span

    def to_px(p):
        return QPointF((p[0] - lo[0]) * scale, size - (p[1] - lo[1]) * scale)

    QApplication.instance() or QApplication(sys.argv)
    img = QImage(size, size, QImage.Format_RGB32)
    img.fill(QColor("#ffffff"))
    painter = QPainter(img)
    painter.setRenderHint(QPainter.Antialiasing, True)

    # every other cell outline in grey
    painter.setPen(QPen(QColor("#c8ced8"), 1.0))
    for index in keep:
        if index == want:
            continue
        pts = verts[faces[index]][:, other]
        if pts[:, 0].max() < lo[0] or pts[:, 0].min() > hi[0]:
            continue
        if pts[:, 1].max() < lo[1] or pts[:, 1].min() > hi[1]:
            continue
        painter.drawPolygon(QPolygonF([to_px(p) for p in pts]))

    # the target cell
    painter.setPen(QPen(QColor("#e0483c"), 2.4))
    painter.setBrush(QColor(224, 72, 60, 46))
    painter.drawPolygon(QPolygonF([to_px(p) for p in ring]))
    painter.setBrush(Qt.NoBrush)

    # vertices in order
    painter.setPen(QPen(QColor("#1f3a8a"), 1.0))
    painter.setBrush(QColor("#1f3a8a"))
    for idx, p in enumerate(ring):
        painter.drawEllipse(to_px(p), 3.0, 3.0)
        if idx % 3 == 0:
            painter.drawText(to_px(p) + QPointF(4, -4), str(idx))
    painter.end()
    img.save(out)
    print("wrote", out)


if __name__ == "__main__":
    main()
