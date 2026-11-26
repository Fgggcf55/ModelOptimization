import inspect

from OCP.TDocStd import TDocStd_Document
from OCP.XCAFApp import XCAFApp_Application
from OCP.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_ColorGen, XCAFDoc_ColorSurf
from OCP.TCollection import TCollection_ExtendedString
from OCP.STEPCAFControl import STEPCAFControl_Writer
from OCP.Quantity import Quantity_Color, Quantity_TOC_RGB
from OCP.gp import gp_Trsf, gp_Vec, gp_Ax1, gp_Pnt, gp_Dir
from OCP.TopLoc import TopLoc_Location
from OCP.TDataStd import TDataStd_Name
from OCP.TDF import TDF_Label

for obj, name in [
    (XCAFApp_Application, "XCAFApp_Application"),
    (XCAFDoc_DocumentTool, "XCAFDoc_DocumentTool"),
    (STEPCAFControl_Writer, "STEPCAFControl_Writer"),
    (TDataStd_Name, "TDataStd_Name"),
]:
    print("==", name, [m for m in dir(obj) if not m.startswith("_")][:25])

app = XCAFApp_Application.GetApplication_s()
print("app ok", app)
doc = TDocStd_Document(TCollection_ExtendedString("MDTV-XCAF", True))
print("doc ok", doc)
st = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
ct = XCAFDoc_DocumentTool.ColorTool_s(doc.Main())
print("tools", st, ct)
lab = st.NewShape()
print("newshape", lab.EntryDumpToString() if hasattr(lab, "EntryDumpToString") else lab)
print("AddComponent sig:", inspect.signature(st.AddComponent))
print("AddShape sig:", inspect.signature(st.AddShape))
print("SetColor sig:", inspect.signature(ct.SetColor))
print("Writer Transfer sig:", [m for m in dir(STEPCAFControl_Writer) if "ransfer" in m or "rite" in m or "ode" in m])
