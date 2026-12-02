"""Wiring preview: the same three parts as MoI shows them and as we do.

The planar line drawings (`fig_bench3.py`) put the two cell sets on one layer so
they can be read; this one is the viewport view -- the part shaded away, only
the wiring drawn, back faces culled -- so the grid can be looked at the way it
is looked at in MoI.

    python tests/_scratch/fig_wire3.py [out.png]

Left column is MoI's OBJ, right column is our FBX from the product path
(``python -m forgebridge.convert ... --polygon-mode ngons``).  Both are put in
the reference frame with the same shift, and drawn with one camera per part, so
the two columns are the same size and the same angle.
"""
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(HERE))

from PySide6.QtCore import QPointF, QRectF, Qt                          # noqa: E402
from PySide6.QtGui import (QColor, QFont, QGuiApplication, QImage,     # noqa: E402
                           QPainter, QPen)

from fig_bench3 import PARTS, convert                                  # noqa: E402
from ring_match_auto import load_ours, planar_layers                   # noqa: E402
from wire_diff import read, weld                                       # noqa: E402

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(
    "docs/ai-handoff/ForgeBridge_0.10.0_AI_Handoff/img/wire-three-parts.png")

PANEL_W, PANEL_H = 430, 300
PAD_X, PAD_Y, GAP = 14, 10, 12
LABEL, HEADER = 26, 62
COLS = 2

BG = QColor("#ffffff")
INK = QColor("#0f172a")
MUTED = QColor("#64748b")
WIRE = QColor("#1e3a5f")
WIRE_FAR = QColor("#a9b6c6")
GRID = QColor("#e2e8f0")

VIEW = np.array([0.30, 0.90, 0.32])          # camera looks along -VIEW
VIEW = VIEW / np.linalg.norm(VIEW)


def head_on(normal, tilt=0.30, lift=0.14):
    """A near face-on camera: the face's own normal, nudged so it reads as 3D."""
    n = np.asarray(normal, float)
    n = n / np.linalg.norm(n)
    other = np.array([1.0, 0.0, 0.0]) if abs(n[0]) < 0.9 else np.array([0.0, 0.0, 1.0])
    e1 = np.cross(other, n)
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(n, e1)
    v = n + tilt * e1 + lift * e2
    return v / np.linalg.norm(v)


def frame(view):
    up = np.array([0.0, 0.0, 1.0]) if abs(view[2]) < 0.9 else np.array([0.0, 1.0, 0.0])
    e1 = np.cross(up, view)
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(view, e1)
    return e1, e2


def load(path, ref_verts):
    """(verts, polygons) in the reference frame."""
    if str(path).lower().endswith(".fbx"):
        verts, faces = load_ours(str(path), 1000.0)
        verts = verts + (ref_verts.min(axis=0) - verts.min(axis=0))
    else:
        verts, faces = weld(*read(str(path)))
        verts = np.asarray(verts, float)
    return verts, [list(f) for f in faces]


def draw_part(painter, verts, polys, box):
    lo, hi, scale, offx, offy, e1, e2, view = box
    pen = QPen(WIRE)
    pen.setWidthF(0.55)
    pen.setCosmetic(True)
    painter.setPen(pen)

    tris = []
    for f in polys:
        if len(f) < 3:
            continue
        pts = verts[f]
        nrm = np.cross(pts[1] - pts[0], pts[2] - pts[0])
        ln = np.linalg.norm(nrm)
        if ln <= 1e-12:
            continue
        if float(nrm @ view) / ln <= 0.02:           # back face: cull
            continue
        depth = float(pts.mean(axis=0) @ view)
        tris.append((depth, pts))
    tris.sort(key=lambda t: t[0])

    for depth, pts in tris:
        poly = []
        for p in pts:
            u = float(p @ e1)
            v = float(p @ e2)
            poly.append(QPointF((u - lo[0]) * scale + offx,
                                offy + (hi[1] - v) * scale))
        painter.drawPolyline(poly)


def camera(groups, size, view):
    e1, e2 = frame(view)
    pts = np.vstack([g for g in groups if len(g)])
    u = pts @ e1
    v = pts @ e2
    lo = np.array([u.min(), v.min()])
    hi = np.array([u.max(), v.max()])
    span = np.maximum(hi - lo, 1e-6)
    scale = min((size[0] - 2 * PAD_X) / span[0], (size[1] - 2 * PAD_Y) / span[1])
    offx = PAD_X + ((size[0] - 2 * PAD_X) - span[0] * scale) / 2.0
    offy = PAD_Y + ((size[1] - 2 * PAD_Y) - span[1] * scale) / 2.0
    return lo, hi, scale, offx, offy, e1, e2, view


def main():
    QGuiApplication(sys.argv[:1])
    rows = []
    for name, step, ref in PARTS:
        ref_verts, ref_faces = weld(*read(ref))
        ref_verts = np.asarray(ref_verts, float)
        rv, rp = load(ref, ref_verts)
        ov, op = load(convert(step), ref_verts)
        axis, _, _ = planar_layers(ref_verts, ref_faces, limit=1)[0]
        normal = np.zeros(3)
        normal[axis] = 1.0
        rows.append((name, rv, rp, ov, op, head_on(normal)))
        print("%-26s MoI %4d 面 / 我们 %4d 面" % (name, len(rp), len(op)))

    widths = []
    for name, rv, rp, ov, op, view in rows:
        e1, e2 = frame(view)
        pts = np.vstack([rv, ov])
        span_u = float(np.ptp(pts @ e1))
        span_v = float(np.ptp(pts @ e2))
        scale_w = (PANEL_W - 2 * PAD_X) / max(span_u, 1e-6)
        widths.append(int(min(520, max(120, 2 * PAD_Y + span_v * scale_w))))

    width = PAD_X + COLS * PANEL_W + (COLS - 1) * GAP + PAD_X
    height = HEADER + sum(LABEL + h + GAP for h in widths) + PAD_Y
    canvas = QImage(width, height, QImage.Format_RGB32)
    canvas.fill(BG)

    p = QPainter(canvas)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setPen(QPen(INK))
    p.setFont(QFont("Microsoft YaHei", 14, QFont.Bold))
    p.drawText(QRectF(PAD_X, 10, width - 2 * PAD_X, 26),
               Qt.AlignLeft | Qt.AlignVCenter,
               "布线预览：三件零件，MoI 5.0 与 ForgeBridge 同一视角")
    p.setFont(QFont("Microsoft YaHei", 9))
    p.setPen(QPen(MUTED))
    p.drawText(QRectF(PAD_X, 38, width - 2 * PAD_X, 18),
               Qt.AlignLeft | Qt.AlignVCenter,
               "只画线，背面剔除；每行两侧同尺寸同角度。产品路径（n-gons, 保留 1.0），不是 paving 模块。")
    p.end()

    xs = [PAD_X + i * (PANEL_W + GAP) for i in range(COLS)]
    y = HEADER
    for (name, rv, rp, ov, op, view), panel_h in zip(rows, widths):
        box = camera([rv, ov], (PANEL_W, panel_h), view)
        p = QPainter(canvas)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(QPen(INK))
        p.setFont(QFont("Microsoft YaHei", 10, QFont.Bold))
        p.drawText(QRectF(PAD_X, y, PANEL_W * 2, LABEL),
                   Qt.AlignLeft | Qt.AlignVCenter, name)
        p.setPen(QPen(MUTED))
        p.setFont(QFont("Microsoft YaHei", 8))
        p.drawText(QRectF(xs[0], y, PANEL_W, LABEL),
                   Qt.AlignRight | Qt.AlignVCenter, "MoI 5.0 · %d 面" % len(rp))
        p.drawText(QRectF(xs[1], y, PANEL_W, LABEL),
                   Qt.AlignRight | Qt.AlignVCenter, "ForgeBridge · %d 面" % len(op))
        p.end()

        for i, (v, o) in enumerate(((rv, rp), (ov, op))):
            img = QImage(PANEL_W, panel_h, QImage.Format_RGB32)
            img.fill(BG)
            q = QPainter(img)
            q.setRenderHint(QPainter.Antialiasing, True)
            draw_part(q, v, o, box)
            q.end()
            p = QPainter(canvas)
            p.drawImage(int(xs[i]), int(y + LABEL), img)
            p.setPen(QPen(GRID))
            p.drawRect(int(xs[i]), int(y + LABEL), PANEL_W - 1, panel_h - 1)
            p.end()
        y += LABEL + panel_h + GAP

    OUT.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(str(OUT))
    print("wrote", OUT)


if __name__ == "__main__":
    main()
