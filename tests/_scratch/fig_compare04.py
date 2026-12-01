"""One picture of the 04 panel: MoI's cells, ours, and the two on top of each other.

Three faces of the same part, each drawn at its own scale so the wiring can be
compared by eye.  MoI is blue, ours is red; where a line is right the two sit on
top of each other and the third column shows one colour only.

    python tests/_scratch/fig_compare04.py [out.png]
"""
import sys
from pathlib import Path

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np                                              # noqa: E402
from PySide6.QtCore import QPointF, QRectF, Qt                  # noqa: E402
from PySide6.QtGui import (QColor, QFont, QGuiApplication,      # noqa: E402
                           QImage, QPainter, QPen)

import arc_recursion as ar                                      # noqa: E402
import cross_row as CR                                          # noqa: E402
import orders42 as O42                                          # noqa: E402
import other_faces as O                                         # noqa: E402
import weld42 as W                                              # noqa: E402
from forgebridge import paving                                  # noqa: E402

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(
    "docs/ai-handoff/ForgeBridge_0.10.0_AI_Handoff/img/compare-04-three-faces.png")

VERTICALS = [56.0, 110.0, 124.5, 144.5, 164.5, 194.5, 222.0, 234.5, 278.0,
             304.5, 344.5, 382.0]
WAIT = (194.5, 304.5)

BG = QColor("#ffffff")
INK = QColor("#0f172a")
MUTED = QColor("#64748b")
REF = QColor("#1d4ed8")
OUR = QColor("#dc2626")
GRID = QColor("#e2e8f0")

PANEL_W, PANEL_H = 560, 300
PAD_X, PAD_Y = 24, 20
HEADER = 96
LABEL = 30
GAP = 18


def cells_of(index):
    """(rings_ref, rings_ours) in the face's own uv frame."""
    region, cells, cols, rows_ = CR.reference(index)
    ref = [np.asarray(q, float) for q in cells]
    if index == 288:
        regions = paving.decompose(region, VERTICALS, paving.rows(region, VERTICALS),
                                   wait=WAIT)
    elif index == 155:
        regions = paving.decompose(region, cols, rows_, wait=())
    else:
        regions = []
        seq = O42.seq_window(lo105=O42.ROW)
        seq = [t for t in seq if not (t[1] == "V" and abs(t[0] - 185.75) < 1e-9)]
        at = max(k for k, t in enumerate(seq)
                 if t[1] == "V" and abs(t[0] - 115.75) < 1e-9)
        seq.insert(at + 1, (185.75, "V", O42.ROW2, None, None))
        regions = [region]
        for position, axis, vlo, vhi, ub in seq:
            band = (vlo, vhi) if (vlo is not None or vhi is not None) else None
            W.apply_uv(regions, position, axis, band, ub, True)
    ours = []
    for piece in regions:
        for ring in piece:
            ours.append(np.asarray(ring["pts"], float))
    return ref, ours, len(regions)


def bounds(*groups):
    pts = np.vstack([g for group in groups for g in group if len(g)])
    lo, hi = pts.min(axis=0), pts.max(axis=0)
    span = hi - lo
    return lo - span * 0.03, hi + span * 0.03


def painter_for(image, color):
    p = QPainter(image)
    p.setRenderHint(QPainter.Antialiasing, True)
    pen = QPen(color)
    pen.setWidthF(0.9)
    pen.setCosmetic(True)
    p.setPen(pen)
    return p


def draw(p, rings, box, scale):
    lo, hi, w, h = box
    for ring in rings:
        poly = [QPointF((x - lo[0]) * scale + w * 0, h - (y - lo[1]) * scale)
                for x, y in ring]
        p.drawPolyline(poly)


def panel(size, ref_rings, our_rings, which, lo, hi):
    """which: 'ref', 'ours' or 'both'."""
    img = QImage(int(size.width()), int(size.height()),
                 QImage.Format_RGB32)
    img.fill(BG)
    span = hi - lo
    scale = min((size.width() - 2 * PAD_X) / span[0],
                (size.height() - 2 * PAD_Y) / span[1])
    w = (size.width() - 2 * PAD_X)
    h = (size.height() - 2 * PAD_Y)
    offx = PAD_X + (w - span[0] * scale) / 2.0
    offy = PAD_Y + (h - span[1] * scale) / 2.0

    def rings_for(rings, color, width):
        p = painter_for(img, color)
        pen = p.pen()
        pen.setWidthF(width)
        p.setPen(pen)
        for ring in rings:
            poly = [QPointF((x - lo[0]) * scale + offx,
                            offy + (hi[1] - y) * scale) for x, y in ring]
            p.drawPolyline(poly)
        p.end()

    if which in ("ref", "both"):
        rings_for(ref_rings, REF, 1.1)
    if which in ("ours", "both"):
        rings_for(our_rings, OUR if which == "ours" else QColor(220, 38, 38, 190),
                  1.1)
    return img


def main():
    QGuiApplication(sys.argv[:1])
    only = int(sys.argv[2]) if len(sys.argv) > 2 else None
    zoom = None
    if len(sys.argv) >= 7:
        zoom = (float(sys.argv[3]), float(sys.argv[4]),
                float(sys.argv[5]), float(sys.argv[6]))

    faces = [(288, "面 288 · z=0"), (42, "面 42 · z=2.5"), (155, "面 155 · z=15")]
    if only is not None:
        faces = [f for f in faces if f[0] == only]
    global PANEL_W, PANEL_H
    if zoom is not None:
        PANEL_W, PANEL_H = 760, 420

    cols = 3
    width = PAD_X + cols * PANEL_W + (cols - 1) * GAP + PAD_X
    height = HEADER + len(faces) * (LABEL + PANEL_H + GAP) + PAD_Y
    canvas = QImage(width, height, QImage.Format_RGB32)
    canvas.fill(BG)

    p = QPainter(canvas)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setPen(QPen(INK))
    f = QFont("Microsoft YaHei", 15, QFont.Bold)
    p.setFont(f)
    p.drawText(QRectF(PAD_X, 12, width - 2 * PAD_X, 30),
               Qt.AlignLeft | Qt.AlignVCenter, "04 后面板：MoI 5.0 布线 vs ForgeBridge 布线")
    p.setFont(QFont("Microsoft YaHei", 9))
    p.setPen(QPen(MUTED))
    p.drawText(QRectF(PAD_X, 46, width - 2 * PAD_X, 22),
               Qt.AlignLeft | Qt.AlignVCenter,
               "同一张面、同一比例。蓝 = MoI 参考格，红 = 我们的格；第三列叠在一起，线完全重合时只剩一种颜色。")
    p.end()

    x_positions = [PAD_X + i * (PANEL_W + GAP) for i in range(cols)]
    head = ["MoI 5.0", "ForgeBridge", "叠加"]
    y = HEADER
    for index, title in faces:
        ref, ours, count = cells_of(index)
        lo, hi = bounds(ref, ours)
        if zoom is not None:
            lo = np.array(zoom[:2], float)
            hi = np.array(zoom[2:], float)
        p = QPainter(canvas)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(QPen(INK))
        p.setFont(QFont("Microsoft YaHei", 11, QFont.Bold))
        p.drawText(QRectF(PAD_X, y, PANEL_W, LABEL),
                   Qt.AlignLeft | Qt.AlignVCenter,
                   "%s   —   MoI %d 格 / 我们 %d 格" % (title, len(ref), count))
        p.setPen(QPen(MUTED))
        p.setFont(QFont("Microsoft YaHei", 9))
        for i, name in enumerate(head):
            p.drawText(QRectF(x_positions[i], y, PANEL_W, LABEL),
                       Qt.AlignRight | Qt.AlignVCenter, name)
        p.end()

        for i, which in enumerate(("ref", "ours", "both")):
            img = panel(QRectF(0, 0, PANEL_W, PANEL_H), ref, ours, which, lo, hi)
            p = QPainter(canvas)
            p.drawImage(int(x_positions[i]), int(y + LABEL), img)
            p.setPen(QPen(GRID))
            p.drawRect(int(x_positions[i]), int(y + LABEL), PANEL_W - 1, PANEL_H - 1)
            p.end()
        y += LABEL + PANEL_H + GAP

    OUT.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(str(OUT))
    print("wrote", OUT)


if __name__ == "__main__":
    main()
