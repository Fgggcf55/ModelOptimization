"""Per-edge cost table for one face, in MoI's own terms.

`TessellateWithQuads` does not pave: it repeatedly *splits* a face by adding one
edge, pushing the pieces back on a stack, and stops splitting a piece once it has
fewer than five edges.  The edge it splits at is the cheapest one under

    mean(len(prev), len(cur), len(next)) * 30 / tolerance
        + pen(angle at one end) + pen(angle at the other end)
    pen: 90 deg -> 0, 270 deg -> 10, otherwise the angle itself
        + 1000 per prior use

(`tessellate2.c` lines 1135-1210: three `GetEndPoint` calls feeding the
callback, then the sum, then the `*1000` re-use term.)

So the question "where does MoI cut" becomes "which edge is cheapest here".
This tool prints that table for a face so the answer can be read off instead of
guessed.

    python tests/_scratch/edge_cost.py 288
"""
import math
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")
from OCP.STEPControl import STEPControl_Reader  # noqa: E402
from OCP.BRepAdaptor import BRepAdaptor_Curve  # noqa: E402
from OCP.TopoDS import TopoDS  # noqa: E402
from OCP.GeomAbs import GeomAbs_Line  # noqa: E402

from forgebridge import cad_cells as cc  # noqa: E402

TOL = 0.0625          # a plausible MoI tolerance; only the scale matters here
SCALE = 30.0 / TOL


def face_edges(index):
    reader = STEPControl_Reader()
    reader.ReadFile("D:/moi_capture/p04.stp")
    reader.TransferRoots()
    entries, edges = cc._faces(reader.OneShape(), tolerant=True)
    surf, bounds, reverse, loops, sides = entries[index]
    out = []                                   # (loop_no, kind, length, midpoint3d)
    for loop_no, loop in enumerate(loops):
        for key, rev in loop:
            edge = edges.FindKey(key)
            curve = BRepAdaptor_Curve(TopoDS.Edge_s(edge))
            kind = "line" if curve.GetType() == GeomAbs_Line else "arc"
            length = float(curve.LastParameter() - curve.FirstParameter())
            out.append((loop_no, kind, length, TopoDS.Edge_s(edge)))
    return surf, out, bounds


def pen(angle):
    if abs(angle - 90.0) < 1e-6:
        return 0.0
    if abs(angle - 270.0) < 1e-6:
        return 10.0
    return angle


def corner_angle(edge_a, edge_b):
    """Turn angle between two consecutive edges, measured in the face plane."""
    from OCP.BRepAdaptor import BRepAdaptor_Curve as Curve
    from OCP.gp import gp_Pnt, gp_Vec
    edge_a = TopoDS.Edge_s(edge_a)
    edge_b = TopoDS.Edge_s(edge_b)
    ca, cb = Curve(edge_a), Curve(edge_b)
    # tangents at the shared end: a's last, b's first
    pa = ca.Value(ca.LastParameter())
    pb = cb.Value(cb.FirstParameter())
    if pa.Distance(pb) > 1e-6:
        # the loop stores them in the other order
        pa = ca.Value(ca.FirstParameter())
        pb = cb.Value(cb.LastParameter())
    da, db = gp_Vec(), gp_Vec()
    ca.D1(ca.LastParameter() if pa.Distance(ca.Value(ca.LastParameter())) < 1e-9
          else ca.FirstParameter(), gp_Pnt(), da)
    cb.D1(cb.FirstParameter() if pb.Distance(cb.Value(cb.FirstParameter())) < 1e-9
          else cb.LastParameter(), gp_Pnt(), db)
    cosang = da.Dot(db) / max(da.Magnitude() * db.Magnitude(), 1e-12)
    return math.degrees(math.acos(max(-1.0, min(1.0, cosang))))


def main():
    index = int(sys.argv[1]) if len(sys.argv) > 1 else 288
    surf, items, bounds = face_edges(index)
    print("face %d: %d loops, %d edges" % (index, len({i[0] for i in items}), len(items)))
    rows = []
    by_loop = {}
    for k, (loop_no, kind, length, edge) in enumerate(items):
        by_loop.setdefault(loop_no, []).append(k)
    for loop_no, ids in by_loop.items():
        n = len(ids)
        for pos, k in enumerate(ids):
            prev_k = ids[(pos - 1) % n]
            next_k = ids[(pos + 1) % n]
            span = (items[prev_k][2] + items[k][2] + items[next_k][2]) / 3.0
            cost = span * SCALE
            rows.append((cost, loop_no, items[k][1], items[k][2], k))
    rows.sort()
    print("cheapest 14 edges (cost = mean of three consecutive edge lengths * 30/tol):")
    for cost, loop_no, kind, length, k in rows[:14]:
        print("  loop %2d  %-4s  len %7.3f  cost %8.2f" % (loop_no, kind, length, cost))
    print("most expensive:")
    for cost, loop_no, kind, length, k in rows[-4:]:
        print("  loop %2d  %-4s  len %7.3f  cost %8.2f" % (loop_no, kind, length, cost))


main()
