"""Measure the projected motion that a middle-drag produces, in both viewports."""
import os
import sys

os.environ.pop("QT_QPA_PLATFORM", None)

import numpy as np
from PySide6.QtWidgets import QApplication

app = QApplication(sys.argv[:1])

from forgebridge.cad_view import CadView
from forgebridge.navigation import Navigator

R = 40.0


def feel(nav, dx=8.0, dy=0.0, kind="orbit"):
    """Screen displacement of a near-side and a top point for a small drag."""
    pivot = nav.pivot.copy()
    eye = nav.eye()
    forward = pivot - eye
    forward = forward / np.linalg.norm(forward)
    right, up, back = nav.basis()
    near = pivot + back * R          # a point towards the camera
    top = pivot + np.array([0.0, 0.0, R])  # top of the model
    res = {}
    for label, point in (("near", near), ("top", top)):
        res[label] = (float(np.dot(right, point - pivot)), float(np.dot(up, point - pivot)))
    if kind == "orbit":
        nav.orbit(dx, dy)
    else:
        nav.look(dx, dy)
    right, up, back = nav.basis()
    out = {}
    for label, point in (("near", near), ("top", top)):
        out[label] = (float(np.dot(right, point - pivot)), float(np.dot(up, point - pivot)))
    return {k: (round(out[k][0] - res[k][0], 3), round(out[k][1] - res[k][1], 3))
            for k in res}


nav = Navigator(up=(0, 0, 1), pivot=(0, 0, 0), distance=100.0)
print("yaw=0 (camera at +X, up +Z, screen right = +Y)")
print("  drag right  +8px:", feel(nav, 8, 0), " <- near point should move RIGHT for grab feel")
print("yaw=0")
print("  drag down   +8px:", feel(nav, 0, 8), " <- top point should move DOWN for grab feel")
print("  look right  +8px:", feel(nav, 8, 0, kind="look"))

# same measurement through OCC's own projection
cv = CadView()
cv.resize(900, 640)
cv.show()
app.processEvents()
cv._init()
cv.data = {"up": "z"}
cv.nav = Navigator(up=(0, 0, 1), distance=100.0)
cv.nav.set_back((1.0, 0.0, 0.0))
cv.nav.pivot = np.zeros(3)
cv._apply_camera(redraw=False)
p_near = cv.nav.pivot + cv.nav.basis()[2] * R
p_top = np.array([0.0, 0.0, R])
before = {"near": cv.view.Project(*p_near), "top": cv.view.Project(*p_top)}
cv.nav.orbit(8.0, 0.0)
cv._apply_camera(redraw=False)
after = {"near": cv.view.Project(*p_near), "top": cv.view.Project(*p_top)}
print("OCC project, drag right 8px:",
      {k: (round(after[k][0] - before[k][0], 3), round(after[k][1] - before[k][1], 3)) for k in before})

cv.nav.orbit(-8.0, 8.0)   # back to yaw 0, then drag down
cv.nav.orbit(0.0, 0.0)
cv._apply_camera(redraw=False)
before = {"near": cv.view.Project(*p_near), "top": cv.view.Project(*p_top)}
cv.nav.orbit(0.0, 8.0)
cv._apply_camera(redraw=False)
after = {"near": cv.view.Project(*p_near), "top": cv.view.Project(*p_top)}
print("OCC project, drag down 8px:",
      {k: (round(after[k][0] - before[k][0], 3), round(after[k][1] - before[k][1], 3)) for k in before})

# and what a W move does today in an orthographic camera
cv.nav = Navigator(up=(0, 0, 1), distance=100.0)
cv._apply_camera(redraw=False)
scale_before = cv.view.Camera().Scale()
cv.nav.fly({"w"}, 0.5, 640)
cv._apply_camera(redraw=False)
print("W for 0.5s -> camera scale", round(scale_before, 3), "->",
      round(cv.view.Camera().Scale(), 3), "(unchanged means no visible motion)")
cv.close()
