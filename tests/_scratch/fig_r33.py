"""Figure for round 33: the column positions on faces 14/19, before and after.

Three rows on the same u axis -- MoI's export, our grid before the tilt cap was
raised, and our grid after.  The point of the picture is that the old grid put a
vertex in the middle of every MoI cell, and the new one lands on MoI's vertices.

    ./runtime/python.exe tests/_scratch/fig_r33.py [out.png]
"""
import sys
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QGuiApplication, QImage, QPainter,
                           QPen, QBrush)

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(
    "docs/ai-handoff/ForgeBridge_0.10.0_AI_Handoff/img/compare-33-columns-14-19.png")

W, H = 1280, 720
BG = QColor(250, 251, 253)
INK = QColor(24, 32, 44)
MUTED = QColor(110, 122, 138)
RULE = QColor(214, 220, 230)
BLUE = QColor(37, 99, 235)
RED = QColor(220, 38, 38)
GREEN = QColor(22, 163, 74)

U_END = 0.50793636          # bounds of faces 14/19 in u
X0, X1 = 250, 1010          # axis extent in pixels
CELL_MM = 130.0             # one MoI cell across, from the arc length


def px(u):
    return X0 + (u / U_END) * (X1 - X0)


def axis(p):
    p.setPen(QPen(RULE, 2))
    p.drawLine(QPointF(X0 - 10, 0), QPointF(X1 + 10, 0))


def main():
    QGuiApplication(sys.argv)
    img = QImage(W, H, QImage.Format_RGB32)
    img.fill(BG)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setRenderHint(QPainter.TextAntialiasing, True)

    # ---- title -------------------------------------------------------
    p.setPen(INK)
    p.setFont(QFont("Microsoft YaHei", 21, QFont.Bold))
    p.drawText(QPointF(48, 62), "面 14 / 19：MoI 是 7 列，我们原来给 8 列")
    p.setFont(QFont("Microsoft YaHei", 11))
    p.setPen(MUTED)
    p.drawText(QPointF(48, 92),
               "u 参数 0 … 0.50794，一格 %d mm。红点全落在蓝点正中 —— 那就是实测的 66.5 mm。"
               % CELL_MM)

    rows = [
        # (y, colour, label, sub, us, dot)
        (186, BLUE, "MoI 导出", "8 点 / 7 格",
         [U_END * k / 7 for k in range(8)], 7),
        (306, RED, "我们（改前）", "9 点 / 8 格",
         [U_END * k / 8 for k in range(9)], 6),
        (426, GREEN, "我们（改后）", "8 点 / 7 格",
         [U_END * k / 7 for k in range(8)], 7),
    ]

    for y, col, label, sub, us, r in rows:
        p.save()
        p.translate(0, y)
        axis(p)
        p.setPen(QPen(col.darker(115), 2))
        p.setBrush(QBrush(col))
        for u in us:
            p.drawEllipse(QPointF(px(u), 0), r, r)
        # labels
        p.setFont(QFont("Microsoft YaHei", 13, QFont.Bold))
        p.setPen(INK)
        p.drawText(QRectF(48, -26, 190, 24), Qt.AlignRight | Qt.AlignVCenter, label)
        p.setFont(QFont("Microsoft YaHei", 10))
        p.setPen(MUTED)
        p.drawText(QRectF(48, 0, 190, 22), Qt.AlignRight | Qt.AlignVCenter, sub)
        p.restore()

    # ---- the half cell ------------------------------------------------
    y_moi, y_old = 186, 306
    u_mid = U_END * 1 / 8            # our old second vertex
    # One MoI cell, as a bracket on its own row.
    yb = y_moi - 26
    p.setPen(QPen(QColor(150, 40, 40), 1.4))
    p.drawLine(QPointF(px(0), yb + 5), QPointF(px(0), yb))
    p.drawLine(QPointF(px(U_END / 7), yb + 5), QPointF(px(U_END / 7), yb))
    p.drawLine(QPointF(px(0), yb), QPointF(px(U_END / 7), yb))
    p.setFont(QFont("Microsoft YaHei", 9))
    p.drawText(QRectF(px(0) + 4, yb - 20, 240, 18), Qt.AlignLeft, "一格 %d mm" % CELL_MM)
    # The offset: our old vertex sits between two MoI vertices.
    p.setPen(QPen(QColor(180, 60, 60, 170), 1.6, Qt.DashLine))
    p.drawLine(QPointF(px(u_mid), y_moi), QPointF(px(u_mid), y_old))
    p.setPen(QPen(QColor(150, 40, 40), 1.4))
    p.drawLine(QPointF(px(0) + 4, (y_moi + y_old) / 2 - 6),
               QPointF(px(u_mid) - 4, (y_moi + y_old) / 2 - 6))
    p.drawLine(QPointF(px(0) + 4, (y_moi + y_old) / 2 - 12),
               QPointF(px(0) + 4, (y_moi + y_old) / 2))
    p.drawLine(QPointF(px(u_mid) - 4, (y_moi + y_old) / 2 - 12),
               QPointF(px(u_mid) - 4, (y_moi + y_old) / 2))
    p.setFont(QFont("Microsoft YaHei", 9))
    p.drawText(QRectF(px(0) + 6, (y_moi + y_old) / 2 + 4, 300, 20),
               Qt.AlignLeft, "半个格 ≈ 66.5 mm（我们的点落在对方两点正中）")

    # ---- why ----------------------------------------------------------
    box = QRectF(48, 486, 1184, 152)
    p.setPen(QPen(RULE, 1.4))
    p.setBrush(QBrush(QColor(255, 255, 255)))
    p.drawRoundedRect(box, 12, 12)

    p.setPen(INK)
    p.setFont(QFont("Microsoft YaHei", 12, QFont.Bold))
    p.drawText(QPointF(72, 516), "为什么是 8 列：不是成本，是 45° 上限")

    lines = [
        ("7×1 垂度", "0.387 mm（目标 0.5，MoI 自己也是 0.387）", GREEN, "已过"),
        ("7×1 倾斜", "45.40°，被 FB_REDIST_CAP 的 45.0° 拒掉", RED, "被拒"),
        ("MoI 实测", "69.33°（面 14）、64.06°（面 19）", MUTED, "实际水平"),
        ("改动", "FB_REDIST_CAP 45 → 70，垂度仍是唯一判据", BLUE, "已改"),
    ]
    y = 548
    for tag, body, col, verdict in lines:
        p.setFont(QFont("Microsoft YaHei", 10, QFont.Bold))
        p.setPen(col)
        p.drawText(QPointF(76, y), tag)
        p.setFont(QFont("Microsoft YaHei", 10))
        p.setPen(INK)
        p.drawText(QPointF(176, y), body)
        p.setFont(QFont("Microsoft YaHei", 10, QFont.Bold))
        p.setPen(col)
        p.drawText(QPointF(1090, y), verdict)
        y += 24

    # ---- result ------------------------------------------------------
    p.setFont(QFont("Microsoft YaHei", 11, QFont.Bold))
    p.setPen(INK)
    p.drawText(QPointF(48, 682),
               "结果：1,750 → 1,748 三角　V2 5 → 7 面　V3 6 → 8 面（56/56 格逐位相同）")
    p.setFont(QFont("Microsoft YaHei", 10))
    p.setPen(MUTED)
    p.drawText(QPointF(760, 682), "七条门限：面数以外逐位不动")

    p.end()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(OUT))
    print("wrote", OUT, img.width(), "x", img.height())


if __name__ == "__main__":
    main()
