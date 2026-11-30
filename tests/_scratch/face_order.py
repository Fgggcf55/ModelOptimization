"""The bound order of face 288, held in the hand: same 25 wires, different order.

`lone_face.py` handed MoI face 288 by itself and got the reference's 18 cells
exactly -- so the face carries everything needed, and `synth_column.py`'s replica
(16 cells, five columns flipped) lost it when the holes were rebuilt by boolean
cuts, which reorders the bounds.  Section 28 already measured that p04's bound
order is scrambled rather than coordinate-sorted, and 29 that it is file order.

Here the same 25 wires are put into one planar face in three orders and each is
sampled.  If the cells move, bound order is the lever and the replica was never
a fair model of 288.

    python tests/_scratch/face_order.py           # three samples
    python tests/_scratch/face_order.py file      # one of: file reverse umax umin
"""
import os
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np  # noqa: E402

from OCP.STEPControl import STEPControl_Reader, STEPControl_Writer, STEPControl_AsIs  # noqa: E402
from OCP.TopExp import TopExp_Explorer  # noqa: E402
from OCP.TopAbs import TopAbs_FACE, TopAbs_WIRE  # noqa: E402
from OCP.TopoDS import TopoDS  # noqa: E402
from OCP.BRepTools import BRepTools  # noqa: E402
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace  # noqa: E402
from OCP.BRepAdaptor import BRepAdaptor_Surface  # noqa: E402
from OCP.GeomAbs import GeomAbs_Plane  # noqa: E402
from OCP.GProp import GProp_GProps  # noqa: E402
from OCP.BRepGProp import BRepGProp  # noqa: E402

SRC = "D:/moi_capture/p04.stp"
REF_OBJ = "D:/moi_capture/batch_rerun/04_后面板.obj"
DIRS = "D:/moi_capture/_oracle"
REF_U = [56.0, 110.0, 124.5, 144.5, 164.5, 194.5, 222.0, 234.5, 278.0, 304.5,
         344.5, 382.0]


def face288():
    import forgebridge.cad_cells as cc
    reader = STEPControl_Reader()
    reader.ReadFile(SRC)
    reader.TransferRoots()
    shape = reader.OneShape()
    faces = [TopoDS.Face_s(f) for f in cc._children(shape, TopAbs_FACE, TopoDS.Face_s)]
    return faces[288]


def frame(face):
    """(u, v) of a 3-D point in the face's plane frame."""
    surf = BRepAdaptor_Surface(face)
    pln = surf.Plane()
    d = pln.Axis().Direction()
    n = np.array([d.X(), d.Y(), d.Z()], dtype=float)
    o = pln.Location()
    p0 = np.array([o.X(), o.Y(), o.Z()], dtype=float)
    ax = int(np.argmax(np.abs(n)))
    keep = [k for k in range(3) if k != ax]
    return p0, keep


def wire_uv(face, wire):
    from OCP.BRep import BRep_Tool
    from OCP.TopAbs import TopAbs_VERTEX
    p0, keep = frame(face)
    pts = []
    exp = TopExp_Explorer(wire, TopAbs_VERTEX)
    seen = []
    while exp.More():
        v = TopoDS.Vertex_s(exp.Current())
        p = BRep_Tool.Pnt_s(v)
        seen.append((round(float(p.X()), 3), round(float(p.Y()), 3),
                     round(float(p.Z()), 3)))
        exp.Next()
    arr = np.array([[s[0], s[1], s[2]] for s in seen]) - p0
    return np.sort(arr[:, keep], axis=0)


def build(face, order):
    """One planar face, outer wire first, holes in the requested order."""
    wires = []
    exp = TopExp_Explorer(face, TopAbs_WIRE)
    while exp.More():
        wires.append(TopoDS.Wire_s(exp.Current()))
        exp.Next()
    outer = BRepTools.OuterWire_s(face)
    holes = [w for w in wires if not w.IsSame(outer)]
    labelled = [(w, wire_uv(face, w)) for w in holes]
    if order == "file":
        seq = labelled
    elif order == "reverse":
        seq = list(reversed(labelled))
    elif order == "umax":
        seq = sorted(labelled, key=lambda t: -t[1][:, 0].mean())
    elif order == "umin":
        seq = sorted(labelled, key=lambda t: t[1][:, 0].mean())
    elif order.startswith("swap"):
        # file order, two bounds exchanged: does that one column flip and the
        # other 23 holes keep their cuts?  Section 39.9, one variable only.
        a, b = (int(x) for x in order[4:].split("x"))
        seq = list(labelled)
        seq[a - 1], seq[b - 1] = seq[b - 1], seq[a - 1]
    else:
        raise SystemExit("order: file | reverse | umax | umin")
    f = BRepBuilderAPI_MakeFace(outer, True).Face()
    maker = BRepBuilderAPI_MakeFace(f)
    for w, _ in seq:
        maker.Add(w)
    out = maker.Face()
    return out, [round(float(uv[:, 0].mean()), 1) for _, uv in seq]


def check_order(rebuilt):
    """The order the rebuilt face actually holds its wires in."""
    exp = TopExp_Explorer(rebuilt, TopAbs_WIRE)
    n = 0
    while exp.More():
        n += 1
        exp.Next()
    return n


def sample(tag, face, timeout=150):
    import moi_oracle2
    from oracle_mirror import cells
    os.makedirs(DIRS, exist_ok=True)
    stp, obj = "%s/%s.stp" % (DIRS, tag), "%s/%s.obj" % (DIRS, tag)
    if os.path.exists(obj):
        os.remove(obj)
    writer = STEPControl_Writer()
    writer.Transfer(face, STEPControl_AsIs)
    writer.Write(stp)
    if not moi_oracle2.run(stp, obj, timeout=timeout):
        print("  !! MoI produced nothing for %s" % tag)
        return None
    got = cells(obj)
    us = sorted({round(b[0], 1) for b in got} | {round(b[1], 1) for b in got})
    vs = sorted({round(b[2], 1) for b in got} | {round(b[3], 1) for b in got})
    rel = [round(u - us[0], 1) for u in us]
    hit = [u for u in REF_U if any(abs(u - x) <= 0.35 for x in rel)]
    print("  %-8s %2d cells  %2d/%d ref verticals" % (tag, len(got), len(hit), len(REF_U)))
    print("           u rel %s" % rel)
    print("           v     %s" % vs)
    return {"tag": tag, "cells": len(got), "u": rel, "v": vs, "hit": len(hit)}


def main():
    modes = sys.argv[1:] or ["file", "reverse", "umax"]
    face = face288()
    print("face 288: %d wires, area %.1f" % (check_order(face), area_of(face)))
    rows = []
    for m in modes:
        rebuilt, order = build(face, m)
        print("-" * 70)
        print("order %-8s -> rebuilt face with %d wires, hole u order %s"
              % (m, check_order(rebuilt), order[:8]))
        print("           area %.1f" % area_of(rebuilt))
        sys.stdout.flush()
        got = sample("ord_" + m, rebuilt)
        if got:
            rows.append(got)
    print("=" * 70)
    print("%-8s %-6s %-10s %s" % ("order", "cells", "hit", "u"))
    for r in rows:
        print("%-8s %-6d %2d/12      %s" % (r["tag"], r["cells"], r["hit"], r["u"]))
    ref = __import__("oracle_mirror").cells(REF_OBJ, 289.84)
    rus = sorted({round(b[0], 1) for b in ref} | {round(b[1], 1) for b in ref})
    print("%-8s %-6d %2d/12      %s"
          % ("ref", len(ref), 12, [round(u - rus[0], 1) for u in rus]))


def area_of(face):
    props = GProp_GProps()
    BRepGProp.SurfaceProperties_s(face, props)
    return float(props.Mass())


if __name__ == "__main__":
    main()
