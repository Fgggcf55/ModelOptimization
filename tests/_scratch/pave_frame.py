"""Compare the paving frames of the two opposite faces of the same plate.

The honeycomb plate reads ``pitch 6.500 x 13.000 at (-17.000, -17.000)`` on one
side and ``... at (-17.000, -17.232)`` on the other, and the two faces end up
with 32 and 13 rings where MoI has 27 and 26.  This prints, for every planar
face with many openings:

* the surface frame (origin and X/Y directions) and the face orientation;
* the lattice the code derives, in plane UV and mapped back to world;
* the openings' own centroid field in world, so the two readings can be lined up.

    python tests/_scratch/pave_frame.py D:/moi_capture/back_plate.stp
"""

import sys

import numpy as np

from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_Reader
from OCP.TopoDS import TopoDS

from forgebridge.cad_cells import (
    _faces,
    _opening_lattice,
    _paving_axes,
    _paving_shift,
    _plane_loops,
)


def to_world(frame, uv):
    xu, yv, origin = frame
    uv = np.asarray(uv, dtype=float)
    return uv[:, :1] * xu + uv[:, 1:2] * yv + origin


def main(path, minimum=20):
    reader = STEPControl_Reader()
    if reader.ReadFile(path) != IFSelect_RetDone:
        raise SystemExit("cannot read %s" % path)
    reader.TransferRoots()
    shape = reader.OneShape()
    faces, edges = _faces(shape)
    print("faces: %d, edges: %d" % (len(faces), edges.Size()))

    for index, (plane, _, reverse, loops, sides) in enumerate(faces):
        if sides or len(loops) < minimum:
            continue
        rings = []
        for loop in loops:
            points = []
            for key, _ in loop:
                curve = BRepAdaptor_Curve(TopoDS.Edge_s(edges.FindKey(key)))
                points.append(curve.Value(curve.FirstParameter()).Coord())
            rings.append(np.asarray(points, dtype=float))
        outer, holes, frame = _plane_loops(plane, rings)
        xu, yv, origin = frame
        lattice = _opening_lattice(holes, _paving_shift(reverse))
        low, high = outer.min(0), outer.max(0)
        centres = np.array([[h[:, 0].mean(), h[:, 1].mean()] for h in holes])
        world_centres = to_world(frame, centres)

        print()
        print("face %d: %d wires, reverse=%s" % (index, len(loops), reverse))
        print("  frame origin %s" % np.round(origin, 4))
        print("  X dir        %s" % np.round(xu, 4))
        print("  Y dir        %s" % np.round(yv, 4))
        print("  uv span      X %8.3f .. %8.3f   Y %8.3f .. %8.3f"
              % (low[0], high[0], low[1], high[1]))
        world_outer = to_world(frame, outer)
        print("  world span   X %8.3f .. %8.3f   Y %8.3f .. %8.3f"
              % (*np.round(world_outer.min(0)[:2], 3),
                 *np.round(world_outer.max(0)[:2], 3)))
        print("  world Z      %8.3f .. %8.3f"
              % (world_outer[:, 2].min(), world_outer[:, 2].max()))
        print("  centroid world X %s"
              % np.round(sorted({round(float(v), 3) for v in world_centres[:, 0]})[:5], 3))
        print("  centroid world Y %s"
              % np.round(sorted({round(float(v), 3) for v in world_centres[:, 1]})[:5], 3))
        if lattice is None:
            print("  lattice: none")
            continue
        width, height, x0, z0 = lattice
        print("  lattice pitch %.4f x %.4f at uv (%.4f, %.4f)"
              % (width, height, x0, z0))
        first_x = x0 + width * np.ceil((low[0] - x0) / width)
        first_z = z0 + height * np.ceil((low[1] - z0) / height)
        print("  first X line uv %.4f -> world %s"
              % (first_x, np.round(to_world(frame, [[first_x, low[1]]])[0], 4)))
        print("  first Z line uv %.4f -> world %s"
              % (first_z, np.round(to_world(frame, [[low[0], first_z]])[0], 4)))


main(sys.argv[1] if len(sys.argv) > 1 else "D:/moi_capture/back_plate.stp")
