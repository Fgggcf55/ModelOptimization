"""Per-face cell count, ours against MoI's polygon count, as a bar pair.

    python tests/_scratch/face_bars.py [def] [angle] [out.png]

MoI's OBJ keeps n-gons, so one MoI polygon is one paved cell; comparing triangle
counts hides the difference because MoI turns a hexagon into four triangles.
"""
import json, sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPen

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
OUT = Path(sys.argv[3]) if len(sys.argv) > 3 else Path("tests/_scratch/_out/face_bars.png")
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, {})
samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}
moi = json.loads(Path("tests/_scratch/_out/moi_face_counts.json").read_text())

ours = []
for i, (surf, bounds, rev, loops, sides) in enumerate(faces):
    if sides:
        cells = sides[2]["cells"] * sides[0]["cells"]
    elif sides is None:
        p, t, n = C._trim_mesh(surf, bounds, rev, loops, samples)
        cells = len(t) / 2.0
    else:
        p, t, n = C._plane_mesh(surf, rev, loops, samples)[:3]
        cells = len(t) / 2.0
    ours.append(cells)
moi_c = [moi.get(str(i + 1), 0) for i in range(len(faces))]
Path("tests/_scratch/_out/face_cells.json").write_text(
    json.dumps({"ours": ours, "moi": moi_c}))

W, H = 1000, 410
L, R, B, T = 62, 18, 54, 46
app = QGuiApplication([])
img = QImage(W, H, QImage.Format_RGB32)
img.fill(QColor(250, 251, 253))
p = QPainter(img)
p.setRenderHint(QPainter.Antialiasing, True)
p.setRenderHint(QPainter.TextAntialiasing, True)

n = len(faces)
plot_w, plot_h = W - L - R, H - T - B
top = max(max(ours), max(moi_c))
step = 5 * int(np.ceil(top / 5 / 4))
top = step * int(np.ceil(top / step))
slot = plot_w / n

p.setPen(QPen(QColor(226, 230, 238), 1))
p.setFont(QFont("Segoe UI", 9))
for v in range(0, top + 1, step):
    y = T + plot_h - plot_h * v / top
    p.drawLine(L, int(y), W - R, int(y))
    p.setPen(QColor(120, 128, 142))
    p.drawText(QRectF(6, y - 8, L - 12, 16), Qt.AlignRight | Qt.AlignVCenter, str(v))
    p.setPen(QPen(QColor(226, 230, 238), 1))

for i in range(n):
    x = L + slot * (i + 0.5)
    h1 = plot_h * ours[i] / top
    h2 = plot_h * moi_c[i] / top
    w = slot * 0.34
    p.fillRect(QRectF(x - w - 1, T + plot_h - h1, w, max(h1, 1.0)), QColor(214, 84, 74))
    p.fillRect(QRectF(x + 1, T + plot_h - h2, w, max(h2, 1.0)), QColor(96, 128, 186))
    p.setPen(QColor(96, 102, 114))
    p.drawText(QRectF(x - slot * 0.5, T + plot_h + 4, slot, 16),
               Qt.AlignHCenter, str(i + 1))
    ratio = ours[i] / max(moi_c[i], 1)
    if ratio >= 1.5 or ratio <= 0.66:
        p.setPen(QColor(170, 62, 52))
        p.setFont(QFont("Segoe UI", 7))
        p.drawText(QRectF(x - slot * 0.5, T + plot_h + 19, slot, 14),
                   Qt.AlignHCenter, ("%.0fx" if ratio >= 10 else "%.1fx") % ratio)
        p.setFont(QFont("Segoe UI", 9))
        p.setPen(QColor(96, 102, 114))

p.setPen(QColor(60, 66, 78))
p.setFont(QFont("Segoe UI", 11))
p.drawText(QRectF(L, 8, 420, 20), Qt.AlignLeft,
           "cells per CAD face  —  ours %d, MoI %d" % (sum(ours), sum(moi_c)))
p.setFont(QFont("Segoe UI", 9))
p.drawText(QRectF(L, 24, 560, 16), Qt.AlignLeft,
           "face number along the bottom; the multiple is printed where the two differ by 1.5x or more")
p.fillRect(QRectF(L, H - 20, 10, 10), QColor(214, 84, 74))
p.drawText(QRectF(L + 15, H - 22, 60, 14), Qt.AlignLeft, "ours")
p.fillRect(QRectF(L + 62, H - 20, 10, 10), QColor(96, 128, 186))
p.drawText(QRectF(L + 77, H - 22, 60, 14), Qt.AlignLeft, "MoI")
p.end()
img.save(str(OUT))
print("ours %d  MoI %d  wrote %s" % (sum(ours), sum(moi_c), OUT))
