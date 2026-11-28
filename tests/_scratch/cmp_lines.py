"""Overlay the paving lines our rule produces on MoI's actual cell boundaries.

The lines are derived only from the openings (their centres), so if they land on
MoI's boundaries the rule is right and whatever is left is a meshing problem.
"""
import collections
import sys
from pathlib import Path

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPen

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from wire_diff import read, weld  # noqa: E402

LEVEL = float(sys.argv[3]) if len(sys.argv) > 3 else 643.844
OUT = sys.argv[2]


def planar(path, level):
    verts, faces = weld(*read(path))
    keep = []
    for face in faces:
        pts = verts[list(face)]
        nxt = np.roll(pts, -1, axis=0)
        normal = np.cross(pts - pts.mean(0), nxt - pts.mean(0)).sum(axis=0)
        norm = np.linalg.norm(normal)
        if norm <= 1e-12 or abs(normal[1] / norm) < 0.95:
            continue
        if abs(float(pts[:, 1].mean()) - level) > 0.05:
            continue
        keep.append(face)
    if not keep:
        raise SystemExit("no planar layer at %.3f" % level)
    return verts, keep


def rings(verts, faces):
    uses = collections.defaultdict(int)
    for face in faces:
        ring = list(face)
        for a, b in zip(ring, ring[1:] + ring[:1]):
            uses[(min(a, b), max(a, b))] += 1
    border = [k for k, n in uses.items() if n == 1]
    nxt = collections.defaultdict(list)
    for a, b in border:
        nxt[a].append(b)
        nxt[b].append(a)
    seen, out = set(), []
    for start in list(nxt):
        if start in seen:
            continue
        ring = [start]
        seen.add(start)
        cur, prev = start, None
        while True:
            step = [v for v in nxt[cur] if v != prev]
            if not step:
                break
            nv = step[0]
            if nv == start:
                break
            ring.append(nv)
            seen.add(nv)
            prev, cur = cur, nv
        if len(ring) >= 3:
            out.append(ring)
    out.sort(key=len, reverse=True)
    return out


def centre_lines(verts, holes):
    boxes = np.array(
        [[h[:, 0].min(), h[:, 0].max(), h[:, 2].min(), h[:, 2].max()] for h in holes]
    )
    lines = []
    for low_i, high_i in ((0, 1), (2, 3)):
        size = boxes[:, high_i] - boxes[:, low_i]
        typical = float(np.median(size))
        centres = 0.5 * (boxes[:, low_i] + boxes[:, high_i])
        keep = np.sort(centres)
        gap = 0.25 * typical
        merged = [float(keep[0])]
        for value in keep[1:]:
            if value - merged[-1] > gap:
                merged.append(float(value))
            else:
                merged[-1] = 0.5 * (merged[-1] + float(value))
        lines.append(merged)
    return lines


def main():
    verts, faces = planar(sys.argv[1], LEVEL)
    loops = rings(verts, faces)
    holes = [verts[r] for r in loops[1:]]
    xs, zs = centre_lines(verts, holes)
    outer = verts[loops[0]]
    print("holes %d  x-lines %d  z-lines %d" % (len(holes), len(xs), len(zs)))

    scale = 2400.0 / (outer[:, 0].max() - outer[:, 0].min())
    width = 2400
    height = int((outer[:, 2].max() - outer[:, 2].min()) * scale) + 44
    lo = np.array([outer[:, 0].min(), outer[:, 2].min()])
    app = QGuiApplication.instance() or QGuiApplication([])
    img = QImage(width, height, QImage.Format_RGB32)
    img.fill(QColor("#101317"))
    painter = QPainter(img)
    painter.setRenderHint(QPainter.Antialiasing, True)
    font = QFont("Microsoft YaHei", 13)
    painter.setFont(font)
    painter.setPen(QColor("#93a7bf"))
    painter.drawText(
        QRectF(0, 8, width, 28), Qt.AlignLeft,
        "  灰 = MoI 实测的面边界      青 = 只用孔心算出的铺格线      白 = 两者重合",
    )

    def project(x, z):
        return QPointF((x - lo[0]) * scale, 44 + (outer[:, 2].max() - z) * scale)

    painter.setPen(QPen(QColor("#6f8199"), 1.5))
    for face in faces:
        ring = list(face)
        for a, b in zip(ring, ring[1:] + ring[:1]):
            pa, pb = verts[a], verts[b]
            painter.drawLine(project(pa[0], pa[2]), project(pb[0], pb[2]))

    painter.setCompositionMode(QPainter.CompositionMode_Plus)
    painter.setPen(QPen(QColor(40, 200, 215), 2.0))
    top, bottom = outer[:, 2].max(), outer[:, 2].min()
    for x in xs:
        painter.drawLine(project(x, top), project(x, bottom))
    for z in zs:
        painter.drawLine(project(lo[0], z), project(outer[:, 0].max(), z))

    painter.end()
    img.save(OUT)
    print("wrote", OUT, width, "x", height)


if __name__ == "__main__":
    main()
