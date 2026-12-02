"""Same wiring preview as `fig_wire3.py`, but one file per part for a phone.

A 900 px wide sheet with 0.55 px lines is unreadable on a phone: the two
columns each end up ~180 px wide and the lines resample away.  This draws one
part per image, MoI above ours, 1000 px wide, with a 1.4 px pen, so the grid
stays visible when the image is shown at phone width.

    python tests/_scratch/fig_wire3_phone.py [outdir]
"""
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "app"))

from PySide6.QtCore import QRectF, Qt                                   # noqa: E402
from PySide6.QtGui import (QColor, QFont, QGuiApplication, QImage,     # noqa: E402
                           QPainter, QPen)

from fig_bench3 import PARTS, convert                                   # noqa: E402
from fig_wire3 import camera, draw_part, frame, head_on, load           # noqa: E402
from ring_match_auto import planar_layers                               # noqa: E402
from wire_diff import read, weld                                        # noqa: E402

OUTDIR = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("D:/moi_capture/_oracle/wire_phone")

W = 1000
PAD = 18
LABEL = 30
GAP = 14

BG = QColor("#ffffff")
INK = QColor("#0f172a")
MUTED = QColor("#64748b")
GRID = QColor("#cbd5e1")


def panel(verts, polys, box, w, h, pen_w=1.4):
    img = QImage(w, h, QImage.Format_RGB32)
    img.fill(BG)
    q = QPainter(img)
    q.setRenderHint(QPainter.Antialiasing, True)
    pen = QPen(QColor("#123a63"))
    pen.setWidthF(pen_w)
    pen.setCosmetic(True)
    _draw(q, verts, polys, box, pen)
    q.end()
    return img


def _draw(painter, verts, polys, box, pen):
    lo, hi, scale, offx, offy, e1, e2, view = box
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
        if float(nrm @ view) / ln <= 0.02:
            continue
        tris.append((float(pts.mean(axis=0) @ view), pts))
    tris.sort(key=lambda t: t[0])

    for _, pts in tris:
        from PySide6.QtCore import QPointF
        poly = [QPointF((float(p @ e1) - lo[0]) * scale + offx,
                        offy + (hi[1] - float(p @ e2)) * scale) for p in pts]
        painter.drawPolyline(poly)


def main():
    QGuiApplication(sys.argv[:1])
    OUTDIR.mkdir(parents=True, exist_ok=True)

    for idx, (name, step, ref) in enumerate(PARTS):
        ref_verts, ref_faces = weld(*read(ref))
        ref_verts = np.asarray(ref_verts, float)
        rv, rp = load(ref, ref_verts)
        ov, op = load(convert(step), ref_verts)
        axis, _, _ = planar_layers(ref_verts, ref_faces, limit=1)[0]
        normal = np.zeros(3)
        normal[axis] = 1.0
        view = head_on(normal)

        e1, e2 = frame(view)
        pts = np.vstack([rv, ov])
        inner_w = W - 2 * PAD
        span_u = max(float(np.ptp(pts @ e1)), 1e-6)
        span_v = max(float(np.ptp(pts @ e2)), 1e-6)
        ph = int(min(620, max(140, span_v * (inner_w / span_u) + 2 * PAD)))

        height = LABEL + ph + GAP + LABEL + ph + 2 * PAD
        canvas = QImage(W, height, QImage.Format_RGB32)
        canvas.fill(BG)

        p = QPainter(canvas)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(QPen(INK))
        p.setFont(QFont("Microsoft YaHei", 15, QFont.Bold))
        p.drawText(QRectF(PAD, 2, W - 2 * PAD, LABEL), Qt.AlignLeft | Qt.AlignVCenter, name)
        p.end()

        for i, (label, v, o) in enumerate((("MoI 5.0 · %d 面" % len(rp), rv, rp),
                                           ("ForgeBridge · %d 面" % len(op), ov, op))):
            box = camera([rv, ov], (W - 2 * PAD, ph), view)
            box = (box[0], box[1], box[2], box[3] + PAD, box[4], box[5], box[6], box[7])
            img = panel(v, o, box, W - 2 * PAD, ph)
            y = LABEL + i * (ph + GAP + LABEL)
            p = QPainter(canvas)
            p.setRenderHint(QPainter.Antialiasing, True)
            p.setPen(QPen(MUTED))
            p.setFont(QFont("Microsoft YaHei", 12))
            p.drawText(QRectF(PAD, y - LABEL + 4, W - 2 * PAD, LABEL),
                       Qt.AlignRight | Qt.AlignVCenter, label)
            p.drawImage(PAD, int(y), img)
            p.setPen(QPen(GRID))
            p.drawRect(PAD, int(y), W - 2 * PAD - 1, ph - 1)
            p.end()

        out = OUTDIR / ("part%d.png" % (idx + 1))
        canvas.save(str(out))
        print("%-26s MoI %4d / ours %4d  -> %s (%dx%d, %.0f KB)"
              % (name, len(rp), len(op), out, W, height, out.stat().st_size / 1024))


if __name__ == "__main__":
    main()
