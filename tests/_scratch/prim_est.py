import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app")
import numpy as np
from OCP.BRepPrimAPI import (BRepPrimAPI_MakeSphere, BRepPrimAPI_MakeTorus,
                             BRepPrimAPI_MakeCone, BRepPrimAPI_MakeCylinder)
from forgebridge import cad_cells as C
shapes = {"sphere": BRepPrimAPI_MakeSphere(1.0).Shape(),
          "torus": BRepPrimAPI_MakeTorus(3.0, 1.0).Shape(),
          "cone": BRepPrimAPI_MakeCone(1.0, 0.2, 2.0).Shape(),
          "cylinder": BRepPrimAPI_MakeCylinder(1.0, 2.0).Shape()}
for name, shape in shapes.items():
    faces, edges = C._faces(shape, tolerant=True)
    counts, est = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})
    print("%-9s faces %d estimate %5d %s" % (name, len(faces), est,
          [(s[2]["cells"], s[0]["cells"]) for *_, s in faces if s]))
