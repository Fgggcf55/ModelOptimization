"""Flip the replica plate over and ask MoI again: does the choice follow orientation?

Section 37.5 rebuilt face 288's 24 holes on a plate of the face's own bbox and
got 16 cells -- structurally right (12 verticals, first cut at 56) but five
columns picked the other of their two candidates.  The geometry is equivalent,
so the difference has to come from something that is *not* the geometry.  The
last untested axis (37.7) is orientation: inside p04 face 288 lives in a solid
whose face may be REVERSED, and the replica's first cut runs left-to-right while
the reference's runs right-to-left (37.5) -- the fingerprint a reversed face
leaves.

Three samples, all on the same point set:

    base     the replica as built (control, should repeat 37.5's 16 cells)
    flipy    mirrored about the mid-thickness plane: same solid, opposite
             normals, so every face's orientation is turned inside out
    flipx    mirrored in u about the plate's mid-u: layout flipped too, read
             back with u -> umax - u

A mirror is orientation-reversing, so the copied solid comes out inside-out;
the volume sign says so and the solid is reversed before export, which keeps
the point set identical and only flips the topology's handedness.

    python tests/_scratch/replica_flip.py            # all three samples
    python tests/_scratch/replica_flip.py base       # just the control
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
from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeFace,  # noqa: E402
                                BRepBuilderAPI_Transform)
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakePrism  # noqa: E402
from OCP.BRepAdaptor import BRepAdaptor_Surface  # noqa: E402
from OCP.GeomAbs import GeomAbs_Plane  # noqa: E402
from OCP.gp import gp_Pnt, gp_Dir, gp_Ax2, gp_Trsf, gp_Vec  # noqa: E402
from OCP.Bnd import Bnd_Box  # noqa: E402
from OCP.BRepBndLib import BRepBndLib  # noqa: E402
from OCP.BRepGProp import BRepGProp  # noqa: E402
from OCP.GProp import GProp_GProps  # noqa: E402

DIRS = "D:/moi_capture/_oracle"
SRC = "D:/moi_capture/p04.stp"
REF_OBJ = "D:/moi_capture/batch_rerun/04_后面板.obj"
THICK = 12.0
PAD = 1.0

# reference verticals of face 288, read out of the OBJ's cell boxes (37.5)
REF_U = [56.0, 110.0, 124.5, 144.5, 164.5, 194.5, 222.0, 234.5, 278.0, 304.5,
         344.5, 382.0]


def load_face(idx=288):
    import forgebridge.cad_cells as cc
    reader = STEPControl_Reader()
    reader.ReadFile(SRC)
    reader.TransferRoots()
    shape = reader.OneShape()
    faces = [TopoDS.Face_s(f) for f in cc._children(shape, TopAbs_FACE, TopoDS.Face_s)]
    return faces[idx]


def orientation_of(face):
    o = face.Orientation()
    return "REVERSED" if o == TopAbs_REVERSED else (
        "FORWARD" if o == TopAbs_FORWARD else "INTERNAL/EXTERNAL")


def plane_of(face):
    surf = BRepAdaptor_Surface(face)
    n = surf.Plane().Axis().Direction()
    return np.array([n.X(), n.Y(), n.Z()], dtype=float)


def build_replica(face):
    """The plate of 37.5: face bbox, thickness along the face normal, real wires."""
    nrm = plane_of(face)
    box = Bnd_Box()
    BRepBndLib.Add_s(face, box)
    x0, y0, z0, x1, y1, z1 = box.Get()
    lo = np.array([x0, y0, z0])
    hi = np.array([x1, y1, z1])
    size = hi - lo
    ax = int(np.argmax(np.abs(nrm)))
    lo_max = [x1, y1, z1][ax]
    lo_min = [x0, y0, z0][ax]
    size[ax] = THICK + 2.0 * PAD
    lo[ax] = lo_min - PAD if nrm[ax] >= 0 else lo_max - THICK - PAD
    body = BRepPrimAPI_MakeBox(gp_Pnt(*lo), float(size[0]), float(size[1]),
                               float(size[2])).Shape()

    wires = []
    exp = TopExp_Explorer(face, TopAbs_WIRE)
    while exp.More():
        wires.append(TopoDS.Wire_s(exp.Current()))
        exp.Next()
    outer = BRepTools.OuterWire_s(face)
    holes = 0
    for w in wires:
        if w.IsSame(outer):
            continue
        f = BRepBuilderAPI_MakeFace(w, True).Face()
        down = gp_Trsf()
        down.SetTranslation(gp_Vec(-nrm[0] * (PAD + 1.0), -nrm[1] * (PAD + 1.0),
                                   -nrm[2] * (PAD + 1.0)))
        f = BRepBuilderAPI_Transform(f, down, True).Shape()
        run = THICK + 2.0 * (PAD + 1.0)
        tool = BRepPrimAPI_MakePrism(f, gp_Vec(nrm[0] * run, nrm[1] * run,
                                               nrm[2] * run)).Shape()
        body = __import__("OCP.BRepAlgoAPI", fromlist=["x"]).BRepAlgoAPI_Cut(
            body, tool).Shape()
        holes += 1
    # the box actually built (the face's own bbox is not it: thickness is added)
    bl = np.array([lo[0], lo[1], lo[2]])
    bh = bl + np.array([size[0], size[1], size[2]])
    info = {"nrm": nrm, "x0": float(x0), "x1": float(x1),
            "y0": float(y0), "y1": float(y1), "z0": float(z0), "z1": float(z1),
            "bx0": float(bl[0]), "bx1": float(bh[0]),
            "by0": float(bl[1]), "by1": float(bh[1]),
            "bz0": float(bl[2]), "bz1": float(bh[2]),
            "holes": holes, "ax": ax}
    return body, info


def face_signature(body, ax, plane):
    """Orientation + surface normal of the plate's two faces across the normal."""
    rows = []
    exp = TopExp_Explorer(body, TopAbs_FACE)
    while exp.More():
        f = TopoDS.Face_s(exp.Current())
        surf = BRepAdaptor_Surface(f)
        if surf.GetType() == GeomAbs_Plane:
            n = surf.Plane().Axis().Direction()
            v = np.array([n.X(), n.Y(), n.Z()], dtype=float)
            if abs(abs(v[ax]) - 1.0) < 1e-6:
                p = surf.Plane().Location()
                rows.append((round(float([p.X(), p.Y(), p.Z()][ax]), 2),
                             tuple(round(float(t), 2) for t in v),
                             orientation_of(f)))
        exp.Next()
    return sorted(rows)


def volume_sign(shape):
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, props)
    return float(props.Mass())


def mirrored(shape, pnt, direction):
    trsf = gp_Trsf()
    trsf.SetMirror(gp_Ax2(gp_Pnt(*pnt), gp_Dir(*direction)))
    out = BRepBuilderAPI_Transform(shape, trsf, True).Shape()
    vol = volume_sign(out)
    if vol < 0:                       # inside out: put the shell back the right way
        out = out.Reversed()
        vol = volume_sign(out)
    return out, vol


def boxes_of(obj):
    from oracle_mirror import cells
    return cells(obj)


def ubars(boxes):
    return sorted({round(b[0], 1) for b in boxes} | {round(b[1], 1) for b in boxes})


def vbars(boxes):
    return sorted({round(b[2], 1) for b in boxes} | {round(b[3], 1) for b in boxes})


def sample(tag, body, timeout=160):
    import moi_oracle2
    os.makedirs(DIRS, exist_ok=True)
    stp, obj = "%s/%s.stp" % (DIRS, tag), "%s/%s.obj" % (DIRS, tag)
    for p in (obj,):
        if os.path.exists(p):
            os.remove(p)
    writer = STEPControl_Writer()
    writer.Transfer(body, STEPControl_AsIs)
    writer.Write(stp)
    if not moi_oracle2.run(stp, obj, timeout=timeout):
        print("  !! MoI produced nothing for %s" % tag)
        return None
    got = boxes_of(obj)
    print("  %-8s %2d cells   u %s" % (tag, len(got), ubars(got)))
    print("           %s   v %s" % (" " * 12, vbars(got)))
    return got


def main():
    modes = sys.argv[1:] or ["base", "flipy", "flipx"]
    face = load_face()
    nrm = plane_of(face)
    print("face 288: orientation %s  normal (%5.2f,%5.2f,%5.2f)"
          % (orientation_of(face), nrm[0], nrm[1], nrm[2]))

    body, info = build_replica(face)
    print("  plate x %.2f..%.2f  y %.2f..%.2f  z %.2f..%.2f  %d holes"
          % (info["bx0"], info["bx1"], info["by0"], info["by1"], info["bz0"],
             info["bz1"], info["holes"]))
    print("  volume %+.1f   thickness axis %d" % (volume_sign(body), info["ax"]))
    ax = info["ax"]
    print("  face 288 signature across axis %d: %s"
          % (ax, [(o, n) for _, n, o in face_signature(body, ax, 0.0)]))
    mid = {0: (info["bx0"] + info["bx1"]) / 2.0,
           1: (info["by0"] + info["by1"]) / 2.0,
           2: (info["bz0"] + info["bz1"]) / 2.0}[ax]
    pnt = [0.0, 0.0, 0.0]
    pnt[ax] = mid
    direction = [0.0, 0.0, 0.0]
    direction[ax] = 1.0

    ref = boxes_of(REF_OBJ)
    print("reference %2d cells   u %s" % (len(ref), ubars(ref)))
    print("-" * 72)
    sys.stdout.flush()

    results = {}
    if "base" in modes:
        results["base"] = sample("flip_base", body)
        print("-" * 72)
        sys.stdout.flush()

    if "flipy" in modes:
        # mirror about the mid-thickness plane: same point set, opposite normals
        flip, vol = mirrored(body, pnt, direction)
        print("  mirrored about axis %d at %.2f  volume %+.1f" % (ax, mid, vol))
        results["flipy"] = sample("flip_orient", flip)
        print("-" * 72)
        sys.stdout.flush()

    if "flipx" in modes:
        # mirror in u about the plate's mid-u: layout flips, read back u -> x0+x1-u
        u0, u1 = info["x0"], info["x1"]
        p_u = [0.0, 0.0, 0.0]
        p_u[0] = (u0 + u1) / 2.0
        d_u = [1.0, 0.0, 0.0]
        flip, vol = mirrored(body, p_u, d_u)
        print("  mirrored in u at %.2f  volume %+.1f" % ((u0 + u1) / 2.0, vol))
        got = sample("flip_u", flip)
        results["flipx"] = got
        if got:
            back = sorted({round(u0 + u1 - b[0], 1) for b in got}
                          | {round(u0 + u1 - b[1], 1) for b in got})
            print("  flipped back u %s" % back)
            print("  reference    u %s" % [round(u, 1) for u in REF_U])
        print("-" * 72)
        sys.stdout.flush()

    # summary: which reference verticals are recovered
    span = info["bx1"] - info["bx0"]
    for tag, got in results.items():
        if not got:
            continue
        us = set()
        for b in got:
            us.add(round(b[0], 1))
            us.add(round(b[1], 1))
        hit = [u for u in REF_U if any(abs(u - x) <= 0.35 for x in us)]
        near = [round(x, 1) for x in sorted(us) if 0.4 < x < span - 0.4]
        print("%-8s  %2d cells  %2d/%d reference verticals  u %s"
              % (tag, len(got), len(hit), len(REF_U), near))


if __name__ == "__main__":
    main()
