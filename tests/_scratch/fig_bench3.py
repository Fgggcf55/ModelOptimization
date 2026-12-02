"""Three parts, one picture each: MoI's rings on a planar layer against ours.

``bench.py`` already prints the score per part.  This draws the same three
parts so the numbers can be looked at: for every part the largest planar layer
of the reference is taken, and MoI's rings and our rings on that layer are
drawn at the same scale, side by side and overlaid.

    python tests/_scratch/fig_bench3.py [out.png]

Ours is the *product* path (`python -m forgebridge.convert ... --polygon-mode
ngons --retain-ratio 1`), not `forgebridge.paving`: the two are not the same
code and they do not give the same cell count.  That is the point of the
picture.
"""
import subprocess
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "app"))

from PySide6.QtCore import QPointF, QRectF, Qt                    # noqa: E402
from PySide6.QtGui import (QColor, QFont, QGuiApplication,        # noqa: E402
                           QImage, QPainter, QPen)

from ring_match_auto import load_ours, planar_layers, rings_at    # noqa: E402
from wire_diff import read, weld                                  # noqa: E402

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(
    "docs/ai-handoff/ForgeBridge_0.10.0_AI_Handoff/img/bench-three-parts.png")
WORK = Path("D:/moi_capture/_oracle/bench3")

PARTS = [
    ("05 前插模块蜂窝板（规则阵列）", "D:/moi_capture/plate.stp",
     "C:/Users/12345/Documents/MoI批量导出/_current/05_前插模块蜂窝板.obj"),
    ("221 后面板蜂窝板（错缝）", "D:/moi_capture/back_plate.stp",
     "D:/moi_capture/batch_rerun/221_后面板蜂窝板.obj"),
    ("04 后面板（平板）", "D:/moi_capture/p04.stp",
     "D:/moi_capture/batch_rerun/04_后面板.obj"),
]

ARGS = ["--polygon-mode", "ngons", "--retain-ratio", "1", "--angle", "12",
        "--surface-angle", "12", "--overwrite"]

PANEL_W, PANEL_H = 330, 200
PAD_X, PAD_Y, GAP = 10, 8, 10
LABEL, HEADER = 22, 54
COLS = 3

BG = QColor("#ffffff")
INK = QColor("#0f172a")
MUTED = QColor("#64748b")
REF = QColor("#1d4ed8")
OUR = QColor("#dc2626")
GRID = QColor("#e2e8f0")


def convert(step):
    WORK.mkdir(parents=True, exist_ok=True)
    target = WORK / (Path(step).stem + ".fbx")
    if target.is_file():
        return target
    subprocess.run([str(ROOT / "runtime" / "python.exe"), "-m", "forgebridge.convert",
                    step, str(target)] + ARGS, cwd=str(ROOT),
                   capture_output=True, text=True)
    return target


def layers(step, ref):
    """(ref_rings, our_rings, title) on the reference's biggest planar layer."""
    ref_verts, ref_faces = weld(*read(ref))
    ours = convert(step)
    our_verts, our_faces = load_ours(str(ours), 1000.0)
    our_verts = our_verts + (ref_verts.min(axis=0) - our_verts.min(axis=0))

    # the paving face is the biggest layer that actually carries openings; the
    # plain area ranking picks the side wall on 05 (three rings) and the ring
    # ranking picks face 42 over face 288 on 04.
    cand = []
    for axis, level, area in planar_layers(ref_verts, ref_faces, limit=3):
        cand.append((axis, level, area, rings_at(ref_verts, ref_faces, axis, level)))
    rich = [c for c in cand if len(c[3]) >= 10] or cand
    axis, level, area, r_rings = max(rich, key=lambda c: c[2])
    o_rings = rings_at(our_verts, our_faces, axis, level)
    span = ("%s=%.2f" % ("XYZ"[axis], level))
    return r_rings, o_rings, span, area


def panel(size, ref_rings, our_rings, which, lo, hi):
    img = QImage(int(size.width()), int(size.height()), QImage.Format_RGB32)
    img.fill(BG)
    span = np.maximum(hi - lo, 1e-6)
    scale = min((size.width() - 2 * PAD_X) / span[0],
                (size.height() - 2 * PAD_Y) / span[1])
    w = size.width() - 2 * PAD_X
    h = size.height() - 2 * PAD_Y
    offx = PAD_X + (w - span[0] * scale) / 2.0
    offy = PAD_Y + (h - span[1] * scale) / 2.0

    def rings_for(rings, color):
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing, True)
        pen = QPen(color)
        pen.setWidthF(0.9)
        pen.setCosmetic(True)
        p.setPen(pen)
        for ring in rings:
            poly = [QPointF((x - lo[0]) * scale + offx,
                            offy + (hi[1] - y) * scale) for x, y in ring]
            p.drawPolyline(poly)
        p.end()

    if which in ("ref", "both"):
        rings_for(ref_rings, REF)
    if which in ("ours", "both"):
        rings_for(our_rings, OUR if which == "ours" else QColor(220, 38, 38, 190))
    return img


def main():
    QGuiApplication(sys.argv[:1])
    rows = []
    for name, step, ref in PARTS:
        r_rings, o_rings, span, area = layers(step, ref)
        pts = np.vstack(r_rings + o_rings)
        lo = pts.min(axis=0)
        hi = pts.max(axis=0)
        pad = (hi - lo) * 0.03
        rows.append((name, span, r_rings, o_rings, lo - pad, hi + pad))
        print("%-28s %-12s MoI %3d 环 / 我们 %3d 环  area %8.0f"
              % (name, span, len(r_rings), len(o_rings), area))

    width = PAD_X + COLS * PANEL_W + (COLS - 1) * GAP + PAD_X
    height = HEADER + len(rows) * (LABEL + PANEL_H + GAP) + PAD_Y
    canvas = QImage(width, height, QImage.Format_RGB32)
    canvas.fill(BG)

    p = QPainter(canvas)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setPen(QPen(INK))
    p.setFont(QFont("Microsoft YaHei", 14, QFont.Bold))
    p.drawText(QRectF(PAD_X, 10, width - 2 * PAD_X, 26),
               Qt.AlignLeft | Qt.AlignVCenter,
               "三件零件：MoI 5.0 的环 vs ForgeBridge 产品路径的环")
    p.setFont(QFont("Microsoft YaHei", 9))
    p.setPen(QPen(MUTED))
    p.drawText(QRectF(PAD_X, 36, width - 2 * PAD_X, 16),
               Qt.AlignLeft | Qt.AlignVCenter,
               "同一层、同一比例。蓝 = MoI，红 = 我们；第三列叠加，线完全重合时只剩一种颜色。")
    p.end()

    xs = [PAD_X + i * (PANEL_W + GAP) for i in range(COLS)]
    y = HEADER
    for name, span, r_rings, o_rings, lo, hi in rows:
        p = QPainter(canvas)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(QPen(INK))
        p.setFont(QFont("Microsoft YaHei", 9, QFont.Bold))
        p.drawText(QRectF(PAD_X, y, PANEL_W * 3, LABEL),
                   Qt.AlignLeft | Qt.AlignVCenter,
                   "%s — %s — MoI %d 环 / 我们 %d 环"
                   % (name, span, len(r_rings), len(o_rings)))
        p.setPen(QPen(MUTED))
        p.setFont(QFont("Microsoft YaHei", 8))
        for i, head in enumerate(("MoI 5.0", "ForgeBridge", "叠加")):
            p.drawText(QRectF(xs[i], y, PANEL_W, LABEL),
                       Qt.AlignRight | Qt.AlignVCenter, head)
        p.end()

        for i, which in enumerate(("ref", "ours", "both")):
            img = panel(QRectF(0, 0, PANEL_W, PANEL_H), r_rings, o_rings, which, lo, hi)
            p = QPainter(canvas)
            p.drawImage(int(xs[i]), int(y + LABEL), img)
            p.setPen(QPen(GRID))
            p.drawRect(int(xs[i]), int(y + LABEL), PANEL_W - 1, PANEL_H - 1)
            p.end()
        y += LABEL + PANEL_H + GAP

    OUT.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(str(OUT))
    print("wrote", OUT)


if __name__ == "__main__":
    main()
