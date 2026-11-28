"""Three-panel wireframe comparison of one planar layer: MoI, ours, overlay.

Usage: compare_plane.py <ours.fbx> <moi.obj> <out.png> [xmin xmax]
"""
import sys
from pathlib import Path

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPen

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from wire_diff import read, weld  # noqa: E402

WIDTH = 2400


def layer_edges(verts, faces, level):
    edges = {}
    for face in faces:
        pts = verts[list(face)]
        nxt = np.roll(pts, -1, axis=0)
        normal = np.cross(pts - pts.mean(0), nxt - pts.mean(0)).sum(axis=0)
        norm = np.linalg.norm(normal)
        if norm <= 1e-12 or abs(normal[1] / norm) < 0.95:
            continue
        if abs(float(pts[:, 1].mean()) - level) > 0.05:
            continue
        ring = list(face)
        for a, b in zip(ring, ring[1:] + ring[:1]):
            lo, hi = min(a, b), max(a, b)
            edges[(lo, hi)] = (verts[lo], verts[hi])
    return edges


def main():
    ours_path, moi_path, out = sys.argv[1], sys.argv[2], sys.argv[3]
    v, f = read(ours_path)
    v = v * 1000.0
    v = v[:, [0, 2, 1]] * np.array([1.0, 1.0, -1.0])
    ours_v, ours_f = weld(v, f)
    moi_v, moi_f = weld(*read(moi_path))
    ours_v = ours_v + (moi_v.min(0) - ours_v.min(0))

    # the layer carrying the most area is the one worth comparing
    areas = {}
    for face in moi_f:
        pts = moi_v[list(face)]
        nxt = np.roll(pts, -1, axis=0)
        n = np.cross(pts - pts.mean(0), nxt - pts.mean(0)).sum(axis=0)
        norm = np.linalg.norm(n)
        if norm <= 1e-12 or abs(n[1] / norm) < 0.95:
            continue
        key = round(float(pts[:, 1].mean()), 3)
        areas[key] = areas.get(key, 0.0) + norm / 2.0
    level = max(areas, key=lambda k: areas[k])
    print("level %.3f  %.0f mm2" % (level, areas[level]))
    ours = layer_edges(ours_v, ours_f, level)
    moi = layer_edges(moi_v, moi_f, level)
    if not ours or not moi:
        raise SystemExit("no planar layer")

    allpts = np.vstack([np.vstack(list(moi.values())), np.vstack(list(ours.values()))])
    lo, hi = allpts.min(0), allpts.max(0)
    if len(sys.argv) > 5:
        lo = np.array([float(sys.argv[4]), lo[1], lo[2]])
        hi = np.array([float(sys.argv[5]), hi[1], hi[2]])
    else:
        lo, hi = lo - 2.0, hi + 2.0
    span = hi - lo
    # A long strip reads best stacked; a zoomed patch reads best in one row.
    row = span[0] / span[2] < 3.0
    px = min(34.0, 1300.0 / span[0]) if row else 2400.0 / span[0]
    panel_w = int(span[0] * px)
    panel = int(span[2] * px)
    gap = 46
    head = 34
    app = QGuiApplication.instance() or QGuiApplication([])
    if row:
        width = 3 * panel_w + 2 * gap
        total_h = panel + head
    else:
        width = panel_w
        total_h = 3 * panel + 2 * gap + 3 * head
    img = QImage(width, total_h, QImage.Format_RGB32)
    img.fill(QColor("#101317"))
    painter = QPainter(img)
    painter.setRenderHint(QPainter.Antialiasing, True)
    font = QFont("Microsoft YaHei", 13)
    font.setLetterSpacing(QFont.AbsoluteSpacing, 1.0)
    painter.setFont(font)

    def make_map(top, left=0):
        def project(p):
            x = left + (p[0] - lo[0]) / span[0] * panel_w
            y = top + head + panel - (p[2] - lo[2]) / span[2] * panel
            return QPointF(x, y)

        return project

    def draw(project, edges, colour, width):
        painter.setPen(QPen(QColor(colour), width))
        for a, b in edges.values():
            painter.drawLine(project(a), project(b))

    if row:
        tops = [0, 0, 0]
        lefts = [0, panel_w + gap, 2 * (panel_w + gap)]
    else:
        tops = [0, panel + gap + head, 2 * (panel + gap + head)]
        lefts = [0, 0, 0]
    labels = [
        "MoI 5.0  ·  %d 条线段" % len(moi),
        "ForgeBridge  ·  %d 条线段" % len(ours),
        "叠加  白=重合  红=只 MoI 有  青=只有我们",
    ]
    for top, left, text in zip(tops, lefts, labels):
        painter.setPen(QColor("#8fa3bb"))
        painter.drawText(QRectF(left, top + 6, panel_w, head), Qt.AlignLeft, "  " + text)

    draw(make_map(tops[0], lefts[0]), moi, "#9fb0c6", 1.6)
    draw(make_map(tops[1], lefts[1]), ours, "#9fb0c6", 1.6)

    # overlay: additive so a coincident line turns white, an unmatched one stays
    # coloured (MoI red, ours cyan)
    project = make_map(tops[2], lefts[2])
    painter.setCompositionMode(QPainter.CompositionMode_Plus)
    painter.setPen(QPen(QColor(210, 60, 60), 2.0))
    for a, b in moi.values():
        painter.drawLine(project(a), project(b))
    painter.setPen(QPen(QColor(40, 200, 215), 2.0))
    for a, b in ours.values():
        painter.drawLine(project(a), project(b))

    painter.end()
    img.save(out)
    print("wrote", out, width, "x", total_h)


if __name__ == "__main__":
    main()
