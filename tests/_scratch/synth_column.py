"""One column, two holes, two nearly-coincident vertical candidates -- ask MoI which.

Section 36.7 left the eight undecided columns of face 288 as: two candidate
u-positions 0.5-8.5 mm apart, one from the upper (disc-with-flats) hole and one
from the lower (rounded rectangle) hole, and MoI picks one of them, 4 up and 4
down.  Nothing on 288 can be varied, so build the column by itself:

    plate 240 x 73.5 (x = u, z = v, thickness along y)
    upper hole  = the 288 upper shape: radius 8.2 disc, two vertical flats at
                  +-7.7, i.e. 15.4 x 16.4, centre v 55.8 -- its only vertical
                  candidate comes from the semicircle midpoints;
    lower hole  = the 288 lower shape: rounded rectangle 15.4 x 15.4, corner
                  radius 2, centre v 15.7 -- its vertical candidate comes from
                  the midpoints of its horizontal straight edges.

Their u-centres differ by delta.  The two vertical candidates are then delta
apart, exactly like a 288 column, and MoI either cuts at the upper centre or at
the lower one (or neither).

    python tests/_scratch/synth_column.py build          # geometry only, no MoI
    python tests/_scratch/synth_column.py one 5.5 80      # one plate + one sample
    python tests/_scratch/synth_column.py sweep           # delta x side, 8 samples
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np  # noqa: E402

from OCP.STEPControl import STEPControl_Writer, STEPControl_AsIs  # noqa: E402
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder  # noqa: E402
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Common, BRepAlgoAPI_Fuse  # noqa: E402
from OCP.gp import gp_Pnt, gp_Ax2, gp_Dir  # noqa: E402

T = 12.0
W, D = 240.0, 73.5
UP_V, LOW_V = 55.8, 15.7
UP_R, UP_FLAT = 8.2, 7.7
LOW_W, LOW_R = 15.4, 2.0

DIRS = ("D:/moi_capture/_oracle")


def flat_disc(cx, cz):
    """Radius 8.2 disc with two vertical flats at cx +- 7.7 (the 288 upper hole)."""
    cyl = BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(cx, -1.0, cz), gp_Dir(0.0, 1.0, 0.0)), UP_R, T + 2.0).Shape()
    box = BRepPrimAPI_MakeBox(gp_Pnt(cx - UP_FLAT, -1.0, cz - 12.0),
                              2 * UP_FLAT, T + 2.0, 24.0).Shape()
    return BRepAlgoAPI_Common(cyl, box).Shape()


def round_rect(cx, cz):
    """15.4 x 15.4 rounded rectangle, corner radius 2 (the 288 lower hole)."""
    half, r = LOW_W / 2.0, LOW_R
    inner = LOW_W - 2 * r
    out = BRepPrimAPI_MakeBox(gp_Pnt(cx - half, -1.0, cz - inner / 2.0),
                              LOW_W, T + 2.0, inner).Shape()
    out = BRepAlgoAPI_Fuse(
        out, BRepPrimAPI_MakeBox(gp_Pnt(cx - inner / 2.0, -1.0, cz - half),
                                 inner, T + 2.0, LOW_W).Shape()).Shape()
    for sx in (-1, 1):
        for sz in (-1, 1):
            cyl = BRepPrimAPI_MakeCylinder(
                gp_Ax2(gp_Pnt(cx + sx * inner / 2.0, -1.0, cz + sz * inner / 2.0),
                       gp_Dir(0.0, 1.0, 0.0)), r, T + 2.0).Shape()
            out = BRepAlgoAPI_Fuse(out, cyl).Shape()
    return out


def hole(kind, cx, cz):
    return flat_disc(cx, cz) if kind == "disc" else round_rect(cx, cz)


def plate(cu, delta, up="disc", lo="rect"):
    """Upper hole at (cu, 55.8), lower hole at (cu + delta, 15.7)."""
    body = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), W, T, D).Shape()
    body = BRepAlgoAPI_Cut(body, hole(up, cu, UP_V)).Shape()
    body = BRepAlgoAPI_Cut(body, hole(lo, cu + delta, LOW_V)).Shape()
    return body


def write(cu, delta, tag="col", up="disc", lo="rect"):
    import os
    os.makedirs(DIRS, exist_ok=True)
    stp = "%s/%s.stp" % (DIRS, tag)
    obj = "%s/%s.obj" % (DIRS, tag)
    writer = STEPControl_Writer()
    writer.Transfer(plate(cu, delta, up, lo), STEPControl_AsIs)
    writer.Write(stp)
    return stp, obj


def who(b, cu, delta, tol=0.3):
    """Classify a u break as the upper hole's centre, the lower hole's, or other."""
    if abs(b - cu) <= tol:
        return "upper"
    if abs(b - (cu + delta)) <= tol:
        return "lower"
    return "other"


def cuts_of(boxes, cu, delta):
    us = sorted({round(b[0], 2) for b in boxes} | {round(b[1], 2) for b in boxes})
    vs = sorted({round(b[2], 2) for b in boxes} | {round(b[3], 2) for b in boxes})
    return ([u for u in us if 0.4 < u < W - 0.4], [v for v in vs if 0.4 < v < D - 0.4])


def sample(cu, delta, quiet=False, up="disc", lo="rect", tag=None):
    """Exactly one MoI run."""
    import moi_oracle2
    from oracle_mirror import cells

    tag = tag or "col_%s_%s" % (str(cu).replace(".", "p"),
                                str(delta).replace(".", "p").replace("-", "m"))
    stp, obj = write(cu, delta, tag, up, lo)
    ok = moi_oracle2.run(stp, obj, timeout=110)
    if not ok:
        print("  !! MoI produced nothing for %s %s cu %s delta %s"
              % (up, lo, cu, delta))
        return None
    boxes = cells(obj)
    cu_c, cv_c = cuts_of(boxes, cu, delta)
    picked = sorted({who(u, cu, delta) for u in cu_c})
    if not quiet:
        print("  %-4s up / %-4s lo  cu %5.1f delta %+4.1f -> %2d cells   u %s  v %s"
              % (up, lo, cu, delta, len(boxes), cu_c, cv_c))
        print("     upper candidate %7.2f  lower candidate %7.2f  -> MoI used %s"
              % (cu, cu + delta, picked))
    return {"cu": cu, "delta": delta, "up": up, "lo": lo, "cells": len(boxes),
            "u": cu_c, "v": cv_c, "picked": picked, "boxes": boxes}


def build_only():
    import arc_recursion as ar
    for delta in (0.5, 5.5):
        stp, _ = write(120.0, delta, "colchk")
        region = ar.load(None, stp, pick="most_loops")
        xs = np.concatenate([q["pts"][:, 0] for q in region])
        ys = np.concatenate([q["pts"][:, 1] for q in region])
        print("delta %+4.1f: %d rings, model bbox %.2f..%.2f x %.2f..%.2f"
              % (delta, len(region), xs.min(), xs.max(), ys.min(), ys.max()))
        for k, ring in enumerate(region):
            p = ring["pts"]
            print("   ring %d  %3d pts  u %7.2f..%7.2f  v %6.2f..%6.2f  area %8.2f"
                  % (k, len(p), p[:, 0].min(), p[:, 0].max(),
                     p[:, 1].min(), p[:, 1].max(), ar.area(p)))
            for i, j, e, span, cuttable in ar.runs(ring):
                n = e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)
                axis = "V" if abs(n[0]) < 1e-6 else ("H" if abs(n[1]) < 1e-6 else "?")
                pos = float(e["mid"][0]) if axis == "V" else float(e["mid"][1])
                print("      run %2d..%2d %s %8.3f len %6.3f %-4s cut %s"
                      % (i, j, axis, pos, e["len"],
                         "line" if e.get("line") else "arc", cuttable))


def sweep():
    rows = []
    for cu in (80.0, 160.0):
        for delta in (0.5, 1.5, 5.5, 7.5):
            got = sample(cu, delta)
            if got:
                rows.append(got)
            print("-" * 70)
            sys.stdout.flush()
    print("%-6s %-6s %-6s %-9s %-9s %-8s %s"
          % ("cu", "delta", "cells", "upper", "lower", "u breaks", "MoI used"))
    for r in rows:
        print("%-6.1f %+6.1f %-6d %-9.2f %-9.2f %-8s %s"
              % (r["cu"], r["delta"], r["cells"], r["cu"], r["cu"] + r["delta"],
                 len(r["u"]), ",".join(r["picked"])))
        print("        u %s   v %s" % (r["u"], r["v"]))


def kinds():
    """Same two positions, hole types swapped around: which candidate wins where.

    All eight sweep plates put a disc-with-flats above and a rounded rectangle
    below, and MoI always took the lower (straight-edge derived) centre.  That
    is confounded: "straight edge beats arc" and "the lower row wins" predict the
    same thing there.  Swap the shapes over and the two hypotheses separate.
    """
    rows = []
    for up, lo, delta, label in (("rect", "disc", 5.5, "shapes swapped"),
                                 ("rect", "rect", 5.5, "both straight"),
                                 ("disc", "disc", 5.5, "both arc"),
                                 ("disc", "rect", -5.5, "lower to the left")):
        got = sample(120.0, delta, up=up, lo=lo,
                     tag="k_%s_%s_%s" % (up, lo, str(delta).replace("-", "m").replace(".", "p")))
        print("     (%s)" % label)
        if got:
            rows.append((label,) + (got,))
        print("-" * 70)
        sys.stdout.flush()
    print("%-20s %-6s %-6s %-9s %-9s %s"
          % ("case", "cells", "upper", "lower", "u breaks", "MoI used"))
    for label, r in rows:
        print("%-20s %-6d %-9.2f %-9.2f %-9s %s"
              % (label, r["cells"], r["cu"], r["cu"] + r["delta"],
                 len(r["u"]), ",".join(r["picked"])))
        print("        u %s   v %s" % (r["u"], r["v"]))


def single(kind, cx, cz):
    """Control: one hole only.  If this does not cut at the hole's centre, the
    two-hole reading above is measuring the grid, not the choice."""
    import os
    import moi_oracle2
    from oracle_mirror import cells

    os.makedirs(DIRS, exist_ok=True)
    tag = "s_%s_%s_%s" % (kind, str(cx).replace(".", "p"), str(cz).replace(".", "p"))
    stp, obj = "%s/%s.stp" % (DIRS, tag), "%s/%s.obj" % (DIRS, tag)
    body = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), W, T, D).Shape()
    body = BRepAlgoAPI_Cut(body, hole(kind, cx, cz)).Shape()
    writer = STEPControl_Writer()
    writer.Transfer(body, STEPControl_AsIs)
    writer.Write(stp)
    if not moi_oracle2.run(stp, obj, timeout=110):
        print("  !! MoI produced nothing for single %s at (%s, %s)" % (kind, cx, cz))
        return None
    boxes = cells(obj)
    us, vs = cuts_of(boxes, cx, 0.0)
    print("  single %-4s at (%6.2f, %5.2f) -> %2d cells   u breaks %s  v breaks %s"
          % (kind, cx, cz, len(boxes), us, vs))
    return boxes


def multi(cus, delta, up="disc", lo="rect"):
    """Several columns at once: does each column still take its right-hand cut?"""
    import os
    import moi_oracle2
    from oracle_mirror import cells

    os.makedirs(DIRS, exist_ok=True)
    tag = "m%d_%s" % (len(cus), str(delta).replace(".", "p").replace("-", "m"))
    stp, obj = "%s/%s.stp" % (DIRS, tag), "%s/%s.obj" % (DIRS, tag)
    body = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), W, T, D).Shape()
    for cu in cus:
        body = BRepAlgoAPI_Cut(body, hole(up, cu, UP_V)).Shape()
        body = BRepAlgoAPI_Cut(body, hole(lo, cu + delta, LOW_V)).Shape()
    writer = STEPControl_Writer()
    writer.Transfer(body, STEPControl_AsIs)
    writer.Write(stp)
    if not moi_oracle2.run(stp, obj, timeout=140):
        print("  !! MoI produced nothing for %d columns" % len(cus))
        return None
    boxes = cells(obj)
    us, vs = cuts_of(boxes, cus[0], delta)
    print("  %d columns at %s  delta %+4.1f (upper %s / lower %s) -> %2d cells"
          % (len(cus), cus, delta, up, lo, len(boxes)))
    print("     u breaks %s" % us)
    print("     v breaks %s" % vs)
    for cu in cus:
        left = [u for u in us if abs(u - cu) < 0.35]
        right = [u for u in us if abs(u - (cu + delta)) < 0.35]
        print("     column %6.1f : upper %s   lower %s"
              % (cu, "used" if left else "-", "used" if right else "-"))
    return {"cus": cus, "delta": delta, "cells": len(boxes), "u": us, "v": vs}


def replica():
    """288's own 24 holes, rebuilt as a plate: does MoI repeat its 18 cells?

    If it does, the whole of face 288 becomes a knob-turning experiment.  The
    holes are taken straight from the face's rings (16 samples per arc), so the
    outlines are a hair polygonal -- if that matters, the cell count will say so.
    """
    import os
    import arc_recursion as ar
    import moi_oracle2
    from oracle_mirror import cells
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeFace  # noqa: E402
    from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism  # noqa: E402
    from OCP.TopoDS import TopoDS  # noqa: E402
    from OCP.gp import gp_Vec  # noqa: E402

    os.makedirs(DIRS, exist_ok=True)
    stp, obj = "%s/replica.stp" % DIRS, "%s/replica.obj" % DIRS
    region = ar.load(288)
    outer = max(range(len(region)), key=lambda k: abs(float(ar.area(region[k]["pts"]))))
    xs = np.concatenate([q["pts"][:, 0] for q in region])
    zs = np.concatenate([q["pts"][:, 1] for q in region])
    print("  face 288 frame u %.2f..%.2f  v %.2f..%.2f  (%d rings)"
          % (xs.min(), xs.max(), zs.min(), zs.max(), len(region)))
    body = BRepPrimAPI_MakeBox(gp_Pnt(float(xs.min()), 0.0, float(zs.min())),
                               float(xs.max() - xs.min()), T,
                               float(zs.max() - zs.min())).Shape()
    holes = 0
    for k, ring in enumerate(region):
        if k == outer:
            continue
        poly = BRepBuilderAPI_MakePolygon()
        for q in ring["pts"]:
            poly.Add(gp_Pnt(float(q[0]), -1.0, float(q[1])))
        poly.Close()
        face = BRepBuilderAPI_MakeFace(poly.Wire()).Face()
        tool = BRepPrimAPI_MakePrism(face, gp_Vec(0.0, T + 2.0, 0.0)).Shape()
        body = BRepAlgoAPI_Cut(body, tool).Shape()
        holes += 1
    print("  rebuilt with %d holes -> %s" % (holes, stp))
    writer = STEPControl_Writer()
    writer.Transfer(body, STEPControl_AsIs)
    writer.Write(stp)
    if not moi_oracle2.run(stp, obj, timeout=160):
        print("  !! MoI produced nothing for the replica")
        return
    got = cells(obj)
    ref = cells("D:/moi_capture/batch_rerun/04_后面板.obj", 289.84)
    print("  replica %d cells, reference %d cells" % (len(got), len(ref)))
    print("  replica u breaks %s" % sorted({round(b[0], 1) for b in got}
                                           | {round(b[1], 1) for b in got}))
    print("  reference u breaks %s" % sorted({round(b[0], 1) for b in ref}
                                             | {round(b[1], 1) for b in ref}))
    a, b = set(got), set(ref)
    print("  identical: %s   off %d + %d" % (a == b, len(b - a), len(a - b)))
    for q in sorted(b - a)[:10]:
        print("    want %s" % (q,))
    for q in sorted(a - b)[:10]:
        print("    got  %s" % (q,))


def replica_true():
    """The same experiment, but the hole prisms are built from face 288's real
    wires -- true arcs, not 16-sample polylines.  If the picks move back onto
    the reference's, the polyline was the whole difference."""
    import os
    from OCP.STEPControl import STEPControl_Reader  # noqa: E402
    from OCP.TopExp import TopExp_Explorer  # noqa: E402
    from OCP.TopAbs import TopAbs_FACE, TopAbs_WIRE  # noqa: E402
    from OCP.TopoDS import TopoDS  # noqa: E402
    from OCP.BRepTools import BRepTools  # noqa: E402
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_Transform  # noqa: E402
    from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism  # noqa: E402
    from OCP.BRepAdaptor import BRepAdaptor_Surface  # noqa: E402
    from OCP.GeomAbs import GeomAbs_Plane  # noqa: E402
    from OCP.gp import gp_Vec, gp_Trsf  # noqa: E402
    from OCP.Bnd import Bnd_Box  # noqa: E402
    from OCP.BRepBndLib import BRepBndLib  # noqa: E402
    import moi_oracle2
    from oracle_mirror import cells

    os.makedirs(DIRS, exist_ok=True)
    stp, obj = "%s/replica_true.stp" % DIRS, "%s/replica_true.obj" % DIRS

    reader = STEPControl_Reader()
    reader.ReadFile("D:/moi_capture/p04.stp")
    reader.TransferRoots()
    shape = reader.OneShape()
    faces = [TopoDS.Face_s(f) for f in
             __import__("forgebridge.cad_cells", fromlist=["x"])._children(
                 shape, TopAbs_FACE, TopoDS.Face_s)]
    face = faces[288]
    surf = BRepAdaptor_Surface(face)
    if surf.GetType() != GeomAbs_Plane:
        print("  !! face 288 is not planar")
        return
    pln = surf.Plane()
    n = pln.Axis().Direction()
    nrm = np.array([n.X(), n.Y(), n.Z()], dtype=float)
    print("  face 288 normal (%5.2f,%5.2f,%5.2f)" % tuple(nrm))

    box = Bnd_Box()
    BRepBndLib.Add_s(face, box)
    x0, y0, z0, x1, y1, z1 = box.Get()
    thick = 12.0
    lo = np.array([x0, y0, z0])
    hi = np.array([x1, y1, z1])
    size = hi - lo
    ax = int(np.argmax(np.abs(nrm)))
    lo_max = [x1, y1, z1][ax]
    lo_min = [x0, y0, z0][ax]
    pad = 1.0
    size[ax] = thick + 2.0 * pad
    lo[ax] = lo_min - pad if nrm[ax] >= 0 else lo_max - thick - pad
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
        try:
            f = BRepBuilderAPI_MakeFace(w, True).Face()
        except Exception as exc:                      # noqa: BLE001
            print("  !! hole wire failed: %s" % exc)
            continue
        # push the prism clear of both plate faces: coplanar booleans leak
        down = gp_Trsf()
        down.SetTranslation(gp_Vec(-nrm[0] * (pad + 1.0), -nrm[1] * (pad + 1.0),
                                   -nrm[2] * (pad + 1.0)))
        f = BRepBuilderAPI_Transform(f, down, True).Shape()
        run = thick + 2.0 * (pad + 1.0)
        tool = BRepPrimAPI_MakePrism(f, gp_Vec(nrm[0] * run, nrm[1] * run,
                                               nrm[2] * run)).Shape()
        body = BRepAlgoAPI_Cut(body, tool).Shape()
        holes += 1
    print("  rebuilt from real wires: %d holes" % holes)
    writer = STEPControl_Writer()
    writer.Transfer(body, STEPControl_AsIs)
    writer.Write(stp)
    if not moi_oracle2.run(stp, obj, timeout=160):
        print("  !! MoI produced nothing for the true-arc replica")
        return
    got = cells(obj)
    ref = cells("D:/moi_capture/batch_rerun/04_后面板.obj", 289.84)
    print("  replica %d cells, reference %d cells" % (len(got), len(ref)))
    print("  replica   u breaks %s" % sorted({round(b[0], 1) for b in got}
                                             | {round(b[1], 1) for b in got}))
    print("  reference u breaks %s" % sorted({round(b[0], 1) for b in ref}
                                             | {round(b[1], 1) for b in ref}))


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "build"
    if mode == "build":
        build_only()
    elif mode == "replica":
        replica()
    elif mode == "replica_true":
        replica_true()
    elif mode == "kinds":
        kinds()
    elif mode == "multi":
        cus = [float(t) for t in sys.argv[2].split(",")]
        multi(cus, float(sys.argv[3]) if len(sys.argv) > 3 else 5.5)
    elif mode == "single":
        single(sys.argv[2] if len(sys.argv) > 2 else "disc",
               float(sys.argv[3]) if len(sys.argv) > 3 else 120.0,
               float(sys.argv[4]) if len(sys.argv) > 4 else 55.8)
    elif mode == "one":
        delta = float(sys.argv[2]) if len(sys.argv) > 2 else 5.5
        cu = float(sys.argv[3]) if len(sys.argv) > 3 else 120.0
        sample(cu, delta)
    elif mode == "sweep":
        sweep()
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
