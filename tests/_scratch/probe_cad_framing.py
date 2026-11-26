import os
import sys

os.environ.pop("QT_QPA_PLATFORM", None)

from PySide6.QtWidgets import QApplication

app = QApplication(sys.argv[:1])

from forgebridge.cad_view import CadView
from forgebridge.navigation import Navigator

cv = CadView()
cv.resize(900, 640)
cv.show()
app.processEvents()
cv._init()
cv.data = {"up": "z"}

print("view size:", cv.view.Size(), "window:", cv.view.Window().Size())
cv.nav = Navigator(up=(0, 0, 1))
cv.nav.frame((0.0, 0.0, 0.0), 50.0)
cv._apply_camera(redraw=False)
print("world height:", cv.nav.world_height(), "cam scale:", cv.view.Camera().Scale())

# Project the top/bottom/left/right of a box spanning +-50 in x/y/z.
for label, point in (("top", (0, 0, 50)), ("bottom", (0, 0, -50)),
                     ("left", (-50, 0, 0)), ("right", (50, 0, 0))):
    x, y = cv.view.Project(*point)
    print(f"  {label:7s} world={point} -> pixel=({x:.1f}, {y:.1f})")

print("viewport size used by Project:", cv.view.Size())
print("scene margins: expect top near 0 and bottom near height, left/right inside")
cv.close()
