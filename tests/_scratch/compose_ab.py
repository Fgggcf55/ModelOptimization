"""Compose two renders side by side for A/B comparisons.

Usage: compose_ab.py <left.png> <right.png> <out.png>
"""
import sys

from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter


def main():
    app = QGuiApplication.instance() or QGuiApplication([])
    left, right, out = sys.argv[1], sys.argv[2], sys.argv[3]
    a = QImage(left)
    b = QImage(right)
    canvas = QImage(a.width() + b.width() + 4, max(a.height(), b.height()), QImage.Format_RGB32)
    canvas.fill(QColor('#000000'))
    painter = QPainter(canvas)
    painter.drawImage(0, 0, a)
    painter.drawImage(a.width() + 4, 0, b)
    painter.end()
    canvas.save(out)
    print('wrote', out, canvas.width(), canvas.height())


if __name__ == '__main__':
    main()
