"""Scratch: stitch two wireframe shots side by side with captions.

    ab_side.py <left.png> <right.png> <out.png> <left label> <right label>
"""
import sys

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter


def main():
    left, right, out = sys.argv[1], sys.argv[2], sys.argv[3]
    cap_l = sys.argv[4] if len(sys.argv) > 4 else 'A'
    cap_r = sys.argv[5] if len(sys.argv) > 5 else 'B'
    app = QGuiApplication.instance() or QGuiApplication([])
    a, b = QImage(left), QImage(right)
    pad, bar, gap = 18, 54, 10
    w = a.width() + b.width() + pad * 2 + gap
    h = max(a.height(), b.height()) + pad * 2 + bar
    canvas = QImage(w, h, QImage.Format_RGB32)
    canvas.fill(QColor('#ffffff'))

    p = QPainter(canvas)
    p.setRenderHint(QPainter.Antialiasing)
    p.fillRect(QRectF(0, 0, w, bar), QColor('#1f2937'))

    font = QFont('Microsoft YaHei')
    font.setPointSize(15)
    font.setBold(True)
    p.setFont(font)
    p.setPen(QColor('#f9fafb'))
    p.drawText(QRectF(pad, 0, a.width(), bar), Qt.AlignVCenter | Qt.AlignLeft, cap_l)
    p.drawText(QRectF(pad + a.width() + gap, 0, b.width(), bar),
               Qt.AlignVCenter | Qt.AlignLeft, cap_r)

    p.drawImage(pad, bar + pad, a)
    p.drawImage(pad + a.width() + gap, bar + pad, b)

    # Divider and a thin frame so the two views read as one plate.
    p.setPen(QColor('#d1d5db'))
    xm = pad + a.width() + gap // 2
    p.drawLine(xm, bar + pad, xm, bar + pad + max(a.height(), b.height()))
    p.end()
    canvas.save(out)
    print('wrote', out, canvas.width(), canvas.height())


main()
