"""Ground truth for the "hole crosses the outline" failure on 221.

Reads the STEP, finds the planar face with the most wires, and answers three
questions about the wire that the rebuilt face gets wrong:

1. is the source face itself valid (so the CAD wires cannot intersect)?
2. what kind of curve is the outline edge that the hole appears to cross?
3. what is the exact distance between that outline wire and the hole wire?

    python tests/_scratch/wire_probe.py D:/moi_capture/back_plate.stp
"""

import sys

import numpy as np

from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepTools import BRepTools
from OCP.GeomAbs import GeomAbs_BezierCurve, GeomAbs_BSplineCurve, GeomAbs_Circle
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_Reader
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_VERTEX, TopAbs_WIRE
from OCP.TopExp import TopExp, TopExp_Explorer
from OCP.TopoDS import TopoDS

KIND = {
    GeomAbs_Circle: "circle",
    GeomAbs_BSplineCurve: "bspline",
    GeomAbs_BezierCurve: "bezier",
}


def main(path):
    reader = STEPControl_Reader()
    if reader.ReadFile(path) != IFSelect_RetDone:
        raise SystemExit("cannot read %s" % path)
    reader.TransferRoots()
    shape = reader.OneShape()

    best = None
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    while explorer.More():
        face = TopoDS.Face_s(explorer.Current())
        wires = []
        wire = TopExp_Explorer(face, TopAbs_WIRE)
        while wire.More():
            wires.append(TopoDS.Wire_s(wire.Current()))
            wire.Next()
        if best is None or len(wires) > len(best[1]):
            best = (face, wires)
        explorer.Next()
    face, wires = best
    print("face with %d wires, source valid: %s" % (len(wires), BRepCheck_Analyzer(face).IsValid()))

    outer = BRepTools.OuterWire_s(face)
    wires.sort(key=lambda w: not w.IsSame(outer))
    outer, holes = wires[0], wires[1:]

    edges = []
    edge = TopExp_Explorer(outer, TopAbs_EDGE)
    while edge.More():
        item = TopoDS.Edge_s(edge.Current())
        curve = BRepAdaptor_Curve(item)
        first, last = curve.FirstParameter(), curve.LastParameter()
        a = np.array(curve.Value(first).Coord())
        b = np.array(curve.Value(last).Coord())
        edges.append((float(np.linalg.norm(b - a)), KIND.get(curve.GetType(), "line"), a, b))
        edge.Next()
    edges.sort(key=lambda item: -item[0])
    print("outer wire: %d edges; longest %s" % (len(edges), [round(e[0], 2) for e in edges[:6]]))
    for length, kind, a, b in edges[:6]:
        print("  edge %-8s len %6.3f  %s .. %s" % (kind, length, np.round(a, 3), np.round(b, 3)))

    rows = []
    for index, hole in enumerate(holes):
        distance = BRepExtrema_DistShapeShape(outer, hole)
        distance.Perform()
        box = np.array(
            [BRep_Tool.Pnt_s(TopoDS.Vertex_s(v)).Coord() for v in _vertices(hole)]
        )
        rows.append((distance.Value(), index, _count(hole), box.min(0), box.max(0)))
    rows.sort()
    for gap, index, edges, low, high in rows[:8]:
        print(
            "  hole %3d: gap %8.4f mm  %d edges  bbox %s..%s"
            % (index, gap, edges, np.round(low, 3), np.round(high, 3))
        )


def _vertices(wire):
    found = TopExp_Explorer(wire, TopAbs_VERTEX)
    while found.More():
        yield found.Current()
        found.Next()


def _count(wire):
    found, explorer = TopExp_Explorer(wire, TopAbs_EDGE), 0
    while found.More():
        explorer += 1
        found.Next()
    return explorer


main(sys.argv[1] if len(sys.argv) > 1 else "D:/moi_capture/back_plate.stp")
