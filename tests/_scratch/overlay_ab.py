"""Overlay two line renders: left file in red, right file in cyan, agreement in white."""
import sys

import numpy as np
from PySide6.QtGui import QImage


def grey(path, flip):
    image = QImage(path).convertToFormat(QImage.Format_Grayscale8)
    image = image.mirrored(False, flip)
    width, height = image.width(), image.height()
    raw = np.frombuffer(image.constBits(), dtype=np.uint8, count=image.sizeInBytes())
    return raw.reshape(height, image.bytesPerLine())[:, :width].astype(np.float32) / 255.0


def main():
    flip = '--flip-b' in sys.argv
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    a = grey(args[0], False)
    b = grey(args[1], flip)
    if a.shape != b.shape:
        raise SystemExit('size mismatch %s %s' % (a.shape, b.shape))
    out = np.zeros(a.shape + (3,), dtype=np.uint8)
    out[..., 0] = np.clip(a * 255, 0, 255)          # MoI -> red
    out[..., 1] = np.clip(b * 255, 0, 255)          # ours -> green
    out[..., 2] = np.clip(b * 255, 0, 255)          # ours -> blue  => agreement white
    height, width = a.shape
    image = QImage(out.tobytes(), width, height, 3 * width, QImage.Format_RGB888)
    image.save(args[2])
    print('wrote', args[2], width, height)


if __name__ == '__main__':
    main()
