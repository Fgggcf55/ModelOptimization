"""Face 288 on its own: does MoI repeat the reference's 18 cells if the face is
handed over without the solid around it?

37.5 rebuilt the same 24 holes on a plate of the face's own bbox and got 16
cells; flipping that plate over (37.8) changed nothing, and the plate's two
large faces -- one REVERSED with a +Z normal, one FORWARD with a +Z normal, the
first being exactly 288's own signature -- pave identically.  So orientation is
not the difference.

That leaves the face's own bound order and its context inside p04.  A lone face
carries the original wires, in the original order, with nothing else attached:
if MoI paves it to 18 cells, the information needed is in the face itself and
the replica lost it when the holes were rebuilt by boolean cuts.

    python tests/_scratch/lone_face.py            # signature + one sample
    python tests/_scratch/lone_face.py sig        # signature only, no MoI
"""
import os
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np  # noqa: E402

from OCP.STEPControl import STEPControl_Reader, STEPControl_Writer, STEPControl_AsIs  # noqa: E402
from OCP.TopExp import TopExp_Explorer  # noqa: E402
from OCP.TopAbs import TopAbs_FACE, TopAbs_WIRE, TopAbs_REVERSED, TopAbs_FORWARD  # noqa: E402
from OCP.TopoDS import TopoDS  # noqa: E402
from OCP.BRepTools import BRepTools  # noqa: E402
from OCP.BRepAdaptor import BRepAdaptor_Surface  # noqa: E402
from OCP.GeomAbs import GeomAbs_Plane  # noqa: E402
from OCP.Bnd import Bnd_Box  # noqa: E402
from OCP.BRepBndLib import BRepBndLib  # noqa: E402

SRC = "D:/moi_capture/p04.stp"
REF_OBJ = "D:/moi_capture/batch_rerun/04_后面板.obj"
DIRS = "D:/moi_capture/_oracle"
REF_U = [56.0, 110.0, 124.5, 144.5, 164.5, 194.5, 222.0, 234.5, 278.0, 304.5,
         344.5, 382.0]


def name(face):
    o = face.Orientation()
    return "REVERSED" if o == TopAbs_REVERSED else (
        "FORWARD" if o == TopAbs_FORWARD else "other")


def faces_of_p04():
    import forgebridge.cad_cells as cc
    reader = STEPControl_Reader()
    reader.ReadFile(SRC)
    reader.TransferRoots()
    shape = reader.OneShape()
    return [TopoDS.Face_s(f) for f in cc._children(shape, TopAbs_FACE, TopoDS.Face_s)]


def plane_of(face):
    surf = BRepAdaptor_Surface(face)
    if surf.GetType() != GeomAbs_Plane:
        return None, None
    d = surf.Plane().Axis().Direction()
    n = np.array([d.X(), d.Y(), d.Z()], dtype=float)
    loc = surf.Plane().Location()
    p = np.array([loc.X(), loc.Y(), loc.Z()], dtype=float)
    return n, p


def signature(faces, idx=288, win=16.0):
    target = faces[idx]
    n0, p0 = plane_of(target)
    print("face %d: %s  normal (%5.2f,%5.2f,%5.2f)  origin (%9.2f,%9.2f,%9.2f)"
          % (idx, name(target), n0[0], n0[1], n0[2], p0[0], p0[1], p0[2]))
    print("parallel faces within %.1f mm (same normal sense, opposite in brackets):" % win)
    for k, f in enumerate(faces):
        n, p = plane_of(f)
        if n is None:
            continue
        if abs(abs(float(n @ n0)) - 1.0) > 1e-6:
            continue
        d = float((p - p0) @ n0)
        if abs(d) > win:
            continue
        sense = "+" if float(n @ n0) > 0 else "-"
        wires = 0
        exp = TopExp_Explorer(f, TopAbs_WIRE)
        while exp.More():
            wires += 1
            exp.Next()
        print("  face %3d  %-8s normal %s  offset %+7.2f  %3d wires"
              % (k, name(f), sense, d, wires))


def lone(idx=288, tag="lone288"):
    faces = faces_of_p04()
    face = faces[idx]
    os.makedirs(DIRS, exist_ok=True)
    stp, obj = "%s/%s.stp" % (DIRS, tag), "%s/%s.obj" % (DIRS, tag)
    if os.path.exists(obj):
        os.remove(obj)
    writer = STEPControl_Writer()
    writer.Transfer(face, STEPControl_AsIs)
    writer.Write(stp)
    import moi_oracle2
    from oracle_mirror import cells
    if not moi_oracle2.run(stp, obj, timeout=160):
        print("  !! MoI produced nothing for the lone face")
        return
    got = cells(obj)
    us = sorted({round(b[0], 1) for b in got} | {round(b[1], 1) for b in got})
    vs = sorted({round(b[2], 1) for b in got} | {round(b[3], 1) for b in got})
    span = us[-1] - us[0]
    rel = [round(u - us[0], 1) for u in us]
    print("  lone face 288 -> %2d cells   scale %.4f" % (len(got), span / 425.0))
    print("     u %s" % us)
    print("     v %s" % vs)
    print("     u relative %s" % rel)
    print("     reference   %s" % ([0.0] + REF_U + [425.0]))
    hit = [u for u in REF_U if any(abs(u - x) <= 0.35 * span / 425.0 for x in rel)]
    print("     %d/%d reference verticals hit" % (len(hit), len(REF_U)))
    # and the same face's own cells in the full part, for a like-for-like compare
    ref = cells(REF_OBJ, 289.84)
    rus = sorted({round(b[0], 1) for b in ref} | {round(b[1], 1) for b in ref})
    print("     part cells %2d   u relative %s"
          % (len(ref), [round(u - rus[0], 1) for u in rus]))


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "all"
    if mode in ("sig", "all"):
        signature(faces_of_p04())
    if mode in ("lone", "all"):
        lone()
