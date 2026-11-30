"""List the CAD faces the cell mesher refuses, one by one.

``_faces`` classifies every face of a solid as either a plane with trim loops or
a curved face whose trim runs along the four sides of its UV rectangle.  A face
that fits neither raises, and ``capture`` then throws the whole shape away, so
the part silently loses the CAD-cell path altogether — on 04 that is 4 faces out
of 398 costing 13 000 polygons.

This walks the faces separately and prints what each refusal is, so the blast
radius of one uncooperative face is a number instead of a guess.

    face_scan.py <part.stp> [--verbose]
"""

import os
import sys
from collections import Counter

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "app"))

from forgebridge.cad_cells import _children, _faces, _wire_edges  # noqa: E402
from forgebridge.cad_source import read_step  # noqa: E402

from OCP.BRep import BRep_Builder  # noqa: E402
from OCP.BRepAdaptor import BRepAdaptor_Curve2d, BRepAdaptor_Surface  # noqa: E402
from OCP.BRepTools import BRepTools  # noqa: E402
from OCP.TDF import TDF_LabelSequence  # noqa: E402
from OCP.TopAbs import TopAbs_FACE, TopAbs_FORWARD, TopAbs_WIRE  # noqa: E402
from OCP.TopoDS import TopoDS, TopoDS_Compound  # noqa: E402
from OCP.XCAFDoc import XCAFDoc_DocumentTool  # noqa: E402

SURFACES = {
    0: "plane", 1: "cylinder", 2: "cone", 3: "sphere",
    4: "torus", 5: "bezier", 6: "bspline", 7: "revolution",
    8: "extrusion", 9: "offset", 10: "other",
}
CURVES = {0: "line", 1: "circle", 2: "ellipse", 3: "hyperbola", 4: "parabola",
          5: "bezier", 6: "bspline"}


def single(face):
    """A compound holding one face, so ``_faces`` reports on that face alone."""
    compound = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(compound)
    builder.Add(compound, face)
    return compound


def side_gap(edge, face, bounds):
    """How far the edge's pcurve strays from the nearest UV rectangle side."""
    curve = BRepAdaptor_Curve2d(edge, face)
    params = np.linspace(curve.FirstParameter(), curve.LastParameter(), 17)
    pts = np.array([curve.Value(t).Coord() for t in params])
    box = np.asarray(bounds).reshape(2, 2)
    gaps = [(abs(pts[:, fixed] - box[fixed, at]).max(), fixed, at)
            for fixed in (0, 1) for at in (0, 1)]
    gap, fixed, at = min(gaps)
    return float(gap), int(fixed), int(at), float(np.ptp(box[fixed]))


def main():
    path = sys.argv[1]
    verbose = "--verbose" in sys.argv
    doc, _ = read_step(path, lambda *a, **k: None)
    tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    roots = TDF_LabelSequence()
    tool.GetFreeShapes(roots)

    total = 0
    reasons = Counter()
    shown = 0
    for i in range(1, roots.Length() + 1):
        shape = tool.GetShape_s(roots.Value(i))
        for raw in _children(shape, TopAbs_FACE, TopoDS.Face_s):
            total += 1
            try:
                _faces(single(raw))
                continue
            except Exception as exc:          # noqa: BLE001 - the point is to list them
                reasons[str(exc)] += 1
            if shown >= 6 and not verbose:
                continue
            shown += 1
            face = TopoDS.Face_s(raw.Oriented(TopAbs_FORWARD))
            surf = BRepAdaptor_Surface(face)
            bounds = BRepTools.UVBounds_s(face)
            wires = list(_children(face, TopAbs_WIRE, TopoDS.Wire_s))
            print("face %3d  %-9s  wires %d  uv %s"
                  % (total, SURFACES.get(int(surf.GetType()), "?"), len(wires),
                     np.round(np.asarray(bounds).reshape(2, 2), 3).tolist()))
            for wire in wires:
                for edge in _wire_edges(wire, face):
                    curve = BRepAdaptor_Curve2d(edge, face)
                    gap, fixed, at, span = side_gap(edge, face, bounds)
                    corner = np.asarray(bounds).reshape(2, 2)[fixed, at]
                    flag = "" if gap <= 1e-6 else "  <-- %.3g mm off u%d=%g (span %.3g)" % (
                        gap, fixed, corner, span)
                    print("    pcurve %-8s dev %8.2e u%d side %d%s"
                          % (CURVES.get(int(curve.GetType()), "?"), gap, fixed, at, flag))

    print("%s: %d faces, %d refused" % (os.path.basename(path), total, sum(reasons.values())))
    for reason, count in reasons.most_common():
        print("   %3d x %s" % (count, reason))


if __name__ == "__main__":
    main()
