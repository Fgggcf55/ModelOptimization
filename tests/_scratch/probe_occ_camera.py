import numpy as np

from OCP.Aspect import Aspect_DisplayConnection
from OCP.OpenGl import OpenGl_GraphicDriver
from OCP.V3d import V3d_Viewer
from OCP.gp import gp_Dir, gp_Pnt

conn = Aspect_DisplayConnection()
driver = OpenGl_GraphicDriver(conn)
viewer = V3d_Viewer(driver)
view = viewer.CreateView()

print("initial scale:", view.Scale(), "at:", view.At(), "eye:", view.Eye(), "proj:", view.Proj())

cam = view.Camera()
print("camera scale:", cam.Scale(), "distance:", cam.Distance())
cam.SetCenter(gp_Pnt(10.0, 20.0, 30.0))
cam.SetEye(gp_Pnt(10.0, 20.0, 130.0))
cam.SetUp(gp_Dir(0.0, 1.0, 0.0))
cam.SetScale(200.0)
print("after camera change -> view.scale:", view.Scale(), "at:", view.At(), "eye:", view.Eye(),
      "up:", view.Up(), "proj:", view.Proj())
print("camera scale now:", view.Camera().Scale())

view.SetProj(0.0, 0.0, 1.0)
view.SetUp(0.0, 1.0, 0.0)
view.SetAt(1.0, 2.0, 3.0)
print("after SetProj -> scale:", view.Scale(), "at:", view.At(), "proj:", view.Proj(), "up:", view.Up())

view.SetScale(2.0)
print("after SetScale(2) -> scale:", view.Scale(), "camera scale:", view.Camera().Scale())

before = view.Scale()
view.SetScale(before * 1.08)
print("multiplicative:", before, "->", view.Scale())
