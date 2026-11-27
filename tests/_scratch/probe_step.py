"""Build controlled probe solids for black-box comparison against MoI.

Every probe is a rectangular plate with square through holes at known
positions, so the whole planar partition can be read by hand from MoI's export.
"""

import sys

from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.gp import gp_Pnt
from OCP.STEPControl import STEPControl_Writer, STEPControl_AsIs


def box(x0, y0, z0, x1, y1, z1):
    return BRepPrimAPI_MakeBox(gp_Pnt(x0, y0, z0), gp_Pnt(x1, y1, z1)).Shape()


def plate(width, height, thick, holes, path):
    shape = box(-width / 2, -height / 2, 0, width / 2, height / 2, thick)
    for cx, cy, size in holes:
        cutter = box(cx - size / 2, cy - size / 2, -1, cx + size / 2, cy + size / 2, thick + 1)
        shape = BRepAlgoAPI_Cut(shape, cutter).Shape()
    writer = STEPControl_Writer()
    writer.Transfer(shape, STEPControl_AsIs)
    writer.Write(path)
    print("wrote", path)


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "D:/moi_capture/probe"
    # One hole: baseline, no neighbour to interact with.
    plate(30, 18, 3, [(0, 0, 5)], out + "/p1_one.stp")
    # Two holes in a row: the narrow rib between them.
    plate(40, 18, 3, [(-7, 0, 5), (7, 0, 5)], out + "/p2_row.stp")
    # Two holes stacked: the rib runs the other way.
    plate(18, 40, 3, [(0, -7, 5), (0, 7, 5)], out + "/p3_col.stp")
    # Three in a row.
    plate(50, 18, 3, [(-14, 0, 5), (0, 0, 5), (14, 0, 5)], out + "/p4_three.stp")
    # Staggered pair, like a honeycomb offset.
    plate(40, 34, 3, [(-7, -8, 5), (7, 8, 5)], out + "/p5_diag.stp")
    # Four holes in a square.
    plate(40, 40, 3, [(-7, -7, 5), (7, -7, 5), (-7, 7, 5), (7, 7, 5)], out + "/p6_quad.stp")


if __name__ == "__main__":
    main()
