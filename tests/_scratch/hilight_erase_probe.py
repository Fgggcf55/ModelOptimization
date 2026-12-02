"""Scratch: does Erase() clear a HilightWithColor presentation, or leave it on screen?

    python tests/_scratch/hilight_erase_probe.py
"""
from OCP.AIS import AIS_InteractiveContext
from OCP.Aspect import Aspect_DisplayConnection
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.Graphic3d import Graphic3d_StructureManager
from OCP.OpenGl import OpenGl_GraphicDriver
from OCP.Prs3d import Prs3d_Drawer
from OCP.Quantity import Quantity_Color, Quantity_TOC_RGB
from OCP.V3d import V3d_Viewer


def main():
    disp = Aspect_DisplayConnection()
    driver = OpenGl_GraphicDriver(disp, False)
    viewer = V3d_Viewer(driver)
    viewer.SetDefaultLights()
    viewer.SetLightOn()
    ctx = AIS_InteractiveContext(viewer)

    from OCP.AIS import AIS_Shape
    boxes = []
    for k in range(3):
        box = AIS_Shape(BRepPrimAPI_MakeBox(10, 10, 10).Shape())
        box.SetLocalTransformation(
            __import__("OCP.gp", fromlist=["gp_Trsf"]).gp_Trsf())
        ctx.Display(box, 1, 0, False)
        boxes.append(box)
    print("displayed", [ctx.IsDisplayed(b) for b in boxes])

    # the tint the app uses for a "reduced" part
    style = Prs3d_Drawer()
    style.SetColor(Quantity_Color(1.0, 0.55, 0.0, Quantity_TOC_RGB))
    style.SetDisplayMode(1)
    ctx.HilightWithColor(boxes[0], style, False)
    print("hilighted before erase", ctx.IsHilighted(boxes[0]))

    ctx.Erase(boxes[0], False)
    print("after Erase:")
    print("  IsDisplayed", ctx.IsDisplayed(boxes[0]))
    print("  IsHilighted", ctx.IsHilighted(boxes[0]))

    from OCP.Graphic3d import Graphic3d_MapOfStructure
    got = Graphic3d_MapOfStructure()
    viewer.StructureManager().DisplayedStructures(got)
    print("  structures still displayed", got.Size())
    print("VERDICT", "highlight survives Erase" if ctx.IsHilighted(boxes[0])
          else "Erase clears the highlight")


if __name__ == "__main__":
    main()
