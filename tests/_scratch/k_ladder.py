"""Face 288's 24 holes, added one at a time in bound order: which bound cuts what.

38.4 showed a lone face 288 paves to the reference's 18 cells, and 38.5 that the
same 25 wires in another bound order do not.  So the input is right and only the
"which line next" rule is missing -- but every attempt to guess that rule on the
full face has failed.  This takes the face apart instead: build a face with the
outer wire plus the *first k* hole wires (file order), sample it, and note which
vertical / horizontal line appears when the k-th hole arrives.  That gives a
"bound -> cut" table, which is a measurement of 288's second cut (V222 vs
H55.8), not another guess at the ordering key.

    python tests/_scratch/k_ladder.py all           # k = 1..24, ~9 min
    python tests/_scratch/k_ladder.py 1 2 3         # chosen k
    python tests/_scratch/k_ladder.py ring2         # outer + ring 2 only
    python tests/_scratch/k_ladder.py rot           # ring 2, each edge first
"""
import json
import os
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np  # noqa: E402

from OCP.STEPControl import STEPControl_Reader, STEPControl_Writer, STEPControl_AsIs  # noqa: E402
from OCP.TopExp import TopExp_Explorer  # noqa: E402
from OCP.TopAbs import TopAbs_FACE, TopAbs_WIRE, TopAbs_EDGE  # noqa: E402
from OCP.TopoDS import TopoDS  # noqa: E402
from OCP.BRepTools import BRepTools  # noqa: E402
from OCP.BRep import BRep_Tool  # noqa: E402
from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeFace,  # noqa: E402
                                BRepBuilderAPI_MakeWire)
from OCP.BRepAdaptor import BRepAdaptor_Surface  # noqa: E402
from OCP.GProp import GProp_GProps  # noqa: E402
from OCP.BRepGProp import BRepGProp  # noqa: E402

SRC = "D:/moi_capture/p04.stp"
REF_OBJ = "D:/moi_capture/batch_rerun/04_后面板.obj"
DIRS = "D:/moi_capture/_oracle"
STORE = DIRS + "/k_ladder.json"
REF_U = [56.0, 110.0, 124.5, 144.5, 164.5, 194.5, 222.0, 234.5, 278.0, 304.5,
         344.5, 382.0]
REF_V = [19.2, 59.3]


def face288():
    import forgebridge.cad_cells as cc
    reader = STEPControl_Reader()
    reader.ReadFile(SRC)
    reader.TransferRoots()
    shape = reader.OneShape()
    faces = [TopoDS.Face_s(f) for f in cc._children(shape, TopAbs_FACE, TopoDS.Face_s)]
    return faces[288]


def origin(face):
    surf = BRepAdaptor_Surface(face)
    o = surf.Plane().Location()
    return np.array([o.X(), o.Y(), o.Z()], dtype=float)


def wires_of(face):
    out = []
    exp = TopExp_Explorer(face, TopAbs_WIRE)
    while exp.More():
        out.append(TopoDS.Wire_s(exp.Current()))
        exp.Next()
    outer = BRepTools.OuterWire_s(face)
    holes = [w for w in out if not w.IsSame(outer)]
    return outer, holes


def wire_centre(face, wire):
    """(u, v) centre of a hole wire in the face frame (u, v are x, y here)."""
    p0 = origin(face)
    uv = []
    from OCP.TopAbs import TopAbs_VERTEX
    exp = TopExp_Explorer(wire, TopAbs_VERTEX)
    while exp.More():
        p = BRep_Tool.Pnt_s(TopoDS.Vertex_s(exp.Current()))
        uv.append((float(p.X()), float(p.Y())))
        exp.Next()
    arr = np.array(uv) - p0[None, :2]
    return float(arr[:, 0].mean()), float(arr[:, 1].mean())


def area_of(face):
    props = GProp_GProps()
    BRepGProp.SurfaceProperties_s(face, props)
    return float(props.Mass())


def build(outer, holes):
    f = BRepBuilderAPI_MakeFace(outer, True).Face()
    maker = BRepBuilderAPI_MakeFace(f)
    for w in holes:
        maker.Add(w)
    return maker.Face()


def moved(wire, du, dv=0.0):
    """The same wire translated inside its plane (u = x, v = y on face 288)."""
    from OCP.gp import gp_Trsf, gp_Vec
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    trsf = gp_Trsf()
    trsf.SetTranslation(gp_Vec(du, dv, 0.0))
    return TopoDS.Wire_s(BRepBuilderAPI_Transform(wire, trsf, True).Shape())


def rotate_wire(wire, shift):
    """Same closed wire, rebuilt starting from its shift-th edge."""
    edges = []
    exp = TopExp_Explorer(wire, TopAbs_EDGE)
    while exp.More():
        edges.append(TopoDS.Edge_s(exp.Current()))
        exp.Next()
    seq = edges[shift:] + edges[:shift]
    maker = BRepBuilderAPI_MakeWire()
    for e in seq:
        maker.Add(e)
    return maker.Wire()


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
    hit = [u for u in REL_RULE if any(abs(u - x) <= 0.35 for x in rel)]
    print("  %-10s %2d cells  %2d/%d ref verticals  u %s  v %s"
          % (tag, len(got), len(hit), len(REF_U), rel, vs))
    sys.stdout.flush()
    return {"tag": tag, "cells": len(got), "u": rel, "v": vs, "hit": len(hit)}


REL_RULE = REF_U


def load_store():
    if os.path.exists(STORE):
        with open(STORE, encoding="utf-8") as handle:
            return json.load(handle)
    return {}


def save_store(data):
    with open(STORE, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=1, ensure_ascii=False)


def new_lines(prev, cur):
    if not prev:
        return [], [], []
    du = [u for u in cur["u"] if not any(abs(u - x) <= 0.35 for x in prev["u"])]
    dv = [v for v in cur["v"] if not any(abs(v - x) <= 0.35 for x in prev["v"])]
    gone = [u for u in prev["u"] if not any(abs(u - x) <= 0.35 for x in cur["u"])]
    return du, dv, gone


def main():
    args = [a for a in sys.argv[1:]]
    face = face288()
    outer, holes = wires_of(face)
    cent = [wire_centre(face, w) for w in holes]
    print("face 288: %d holes in file order, area %.1f" % (len(holes), area_of(face)))
    for i, (cu, cv) in enumerate(cent[:12], 1):
        print("  ring %2d  u %7.1f  v %6.1f" % (i, cu, cv))
    sys.stdout.flush()

    store = load_store()

    if args and args[0].startswith("ring"):
        # outer + one hole only: that hole's two candidate lines, nothing else
        idx = int(args[0][4:])
        tag = "k_ring%d" % idx
        print("-" * 70)
        print("outer + ring %d only (u %.1f v %.1f)" % (idx, cent[idx - 1][0], cent[idx - 1][1]))
        res = sample(tag, build(outer, [holes[idx - 1]]))
        if res:
            store[tag] = res
            save_store(store)
        return

    if args and args[0] == "perm":
        # section 39.9: on the four-wire face (outer + ring 6 + ring 17) the
        # whole choice is one binary -- 104.5 (the lower hole) or 110 (the upper).
        # Permute the three things that could carry it: insertion order, the
        # lower hole's position, the upper hole's identity.
        print("-" * 70)
        print("perm: outer + two holes, u %.1f (ring 17, lower) vs u %.1f (ring 6, upper)"
              % (cent[16][0], cent[5][0]))
        shots = [
            ("perm_base",  [(6, 0.0), (17, 0.0)],  "baseline, upper first"),
            ("perm_swap",  [(17, 0.0), (6, 0.0)],  "insertion order swapped"),
            ("perm_l05",   [(6, 0.0), (17, -0.5)], "lower hole -0.5"),
            ("perm_l15",   [(6, 0.0), (17, -1.5)], "lower hole -1.5"),
            ("perm_l55",   [(6, 0.0), (17, -5.5)], "lower hole -5.5"),
            ("perm_r55",   [(6, 0.0), (17, 5.5)],  "lower hole +5.5"),
            ("perm_up4",   [(4, 0.0), (17, 0.0)],  "upper hole -> ring 4 (%.1f)" % cent[3][0]),
            ("perm_up5",   [(5, 0.0), (17, 0.0)],  "upper hole -> ring 5 (%.1f)" % cent[4][0]),
            ("perm_up3",   [(3, 0.0), (17, 0.0)],  "upper hole -> ring 3 (%.1f)" % cent[2][0]),
        ]
        for tag, spec, note in shots:
            if tag in store and store[tag].get("cells"):
                res = store[tag]
                print("  (cached) %s" % tag)
            else:
                print("  %s -- %s" % (tag, note))
                wires = [moved(holes[i - 1], du) if du else holes[i - 1]
                         for i, du in spec]
                res = sample(tag, build(outer, wires))
                if res:
                    store[tag] = res
                    save_store(store)
        print("-" * 70)
        for tag, spec, note in shots:
            res = store.get(tag)
            if res:
                inner = [u for u in res["u"] if 1.0 < u < 424.0]
                print("  %-10s %d cells  inner u %s   # %s"
                      % (tag, res["cells"], inner, note))
        return

    if args and args[0] == "pick":
        # outer + an explicit list of holes: the smallest witness of a flip
        idx = [int(a) for a in args[1:]]
        tag = "k_pick_" + "_".join(str(i) for i in idx)
        print("-" * 70)
        print("outer + rings %s (%s)"
              % (idx, ["%.1f/%.1f" % cent[i - 1] for i in idx]))
        res = sample(tag, build(outer, [holes[i - 1] for i in idx]))
        if res:
            store[tag] = res
            save_store(store)
        return

    if args and args[0] == "rot":
        for shift in (0, 1, 2, 3):
            tag = "k_rot%d" % shift
            print("-" * 70)
            print("outer + ring 2, wire rebuilt from edge %d" % shift)
            try:
                wire = rotate_wire(holes[1], shift)
            except Exception as exc:            # noqa: BLE001
                print("  rebuild failed: %s" % exc)
                continue
            res = sample(tag, build(outer, [wire]))
            if res:
                store[tag] = res
                save_store(store)
        return

    if not args or args[0] == "all":
        ks = list(range(1, len(holes) + 1))
    else:
        ks = [int(a) for a in args]

    prev = None
    print("=" * 70)
    print("%-4s %-22s %-4s %-6s %-22s %s" % ("k", "hole added (u,v)", "cell", "hit", "u", "v"))
    for k in ks:
        tag = "k_%02d" % k
        cu, cv = cent[k - 1]
        print("-" * 70)
        print("k=%d  + ring %d at (%.1f, %.1f)" % (k, k, cu, cv))
        if tag in store and store[tag].get("cells"):
            res = store[tag]
            print("  (cached) %d cells u %s v %s" % (res["cells"], res["u"], res["v"]))
        else:
            res = sample(tag, build(outer, holes[:k]))
            if res:
                store[tag] = res
                save_store(store)
        if res:
            du, dv, gone = new_lines(prev, res)
            print("  new: u %s  v %s   lost: u %s" % (du, dv, gone))
            sys.stdout.flush()
            prev = res

    print("=" * 70)
    ref = None
    try:
        from oracle_mirror import cells
        got = cells(REF_OBJ, 289.84)
        us = sorted({round(b[0], 1) for b in got} | {round(b[1], 1) for b in got})
        vs = sorted({round(b[2], 1) for b in got} | {round(b[3], 1) for b in got})
        ref = [round(u - us[0], 1) for u in us], vs, len(got)
    except Exception as exc:                     # noqa: BLE001
        print("ref read failed: %s" % exc)
    if ref:
        print("ref  %2d cells  u %s  v %s" % (ref[2], ref[0], ref[1]))


if __name__ == "__main__":
    main()
