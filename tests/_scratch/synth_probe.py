"""Synthetic parts, so the tie rule can be measured instead of guessed.

A plate with one square hole has exactly two cut directions through the hole, and
their costs are pure edge lengths:

    cut through the u-centre   hits the top/bottom edges, length w  -> (w+2h)/3
    cut through the v-centre   hits the left/right edges, length h  -> (2w+h)/3

so w > h must cut one way, w < h the other, and w == h is a true tie whose
resolution is the thing we have been guessing at for three rounds.

    python tests/_scratch/synth_probe.py one 20 20
    python tests/_scratch/synth_probe.py variants
    python tests/_scratch/synth_probe.py two 40
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np  # noqa: E402

from OCP.STEPControl import STEPControl_Writer, STEPControl_AsIs  # noqa: E402
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder  # noqa: E402
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut  # noqa: E402
from OCP.gp import gp_Pnt, gp_Ax2, gp_Dir  # noqa: E402

import moi_oracle2  # noqa: E402
from oracle_mirror import cells  # noqa: E402

W, D, T = 120.0, 60.0, 12.0
OUT_STP = "D:/moi_capture/_oracle/synth.stp"
OUT_OBJ = "D:/moi_capture/_oracle/synth.obj"


def plate(holes, pw=None, pd=None):
    """Plate in x-z, thickness along y.  holes = [(cx, cz, w, h)] squares."""
    body = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), pw or W, T, pd or D).Shape()
    for cx, cz, w, h in holes:
        tool = BRepPrimAPI_MakeBox(gp_Pnt(cx - w / 2, -1.0, cz - h / 2),
                                   w, T + 2.0, h).Shape()
        body = BRepAlgoAPI_Cut(body, tool).Shape()
    return body


def run(holes, quiet=False, pw=None, pd=None):
    writer = STEPControl_Writer()
    writer.Transfer(plate(holes, pw, pd), STEPControl_AsIs)
    writer.Write(OUT_STP)
    moi_oracle2.run(OUT_STP, OUT_OBJ)
    boxes = cells(OUT_OBJ)
    if not quiet:
        print("  holes %s -> %d cells" % (holes, len(boxes)))
        us = sorted({b[0] for b in boxes} | {b[1] for b in boxes})
        vs = sorted({b[2] for b in boxes} | {b[3] for b in boxes})
        print("    u breaks %s" % us)
        print("    v breaks %s" % vs)
        for b in boxes:
            print("      u %6.1f..%6.1f  v %6.1f..%6.1f" % b)
    return boxes


def cuts(boxes):
    us = sorted({round(b[0], 2) for b in boxes} | {round(b[1], 2) for b in boxes})
    vs = sorted({round(b[2], 2) for b in boxes} | {round(b[3], 2) for b in boxes})
    return ([u for u in us if 0.2 < u < W - 0.2], [v for v in vs if 0.2 < v < D - 0.2])


def variants():
    print("one square hole, centre (60,30):")
    for w, h in ((20.0, 20.0), (24.0, 20.0), (20.0, 24.0), (16.0, 26.0)):
        b = run([(60.0, 30.0, w, h)], quiet=True)
        cu, cv = cuts(b)
        print("  w %4.1f h %4.1f  cost_u %6.2f cost_v %6.2f -> %d cells, u cuts %s v cuts %s"
              % (w, h, (w + 2 * h) / 3, (2 * w + h) / 3, len(b), cu, cv))


def two(gap):
    print("two squares 20x20, at (60-gap/2,30) and (60+gap/2,30):")
    for g in (gap, gap + 10, gap + 20):
        cx1, cx2 = 60.0 - g / 2, 60.0 + g / 2
        b = run([(cx1, 30.0, 20.0, 20.0), (cx2, 30.0, 20.0, 20.0)], quiet=True)
        cu, cv = cuts(b)
        print("  gap %4.1f -> %d cells, u cuts %s v cuts %s" % (g, len(b), cu, cv))


def square_plate():
    print("120x120 plate, hole at centre (60,60): cut lengths are equal on both axes")
    for w, h in ((20.0, 20.0), (16.0, 26.0), (26.0, 16.0)):
        b = run([(60.0, 60.0, w, h)], quiet=True, pw=120.0, pd=120.0)
        us = sorted({round(x[0], 2) for x in b} | {round(x[1], 2) for x in b})
        vs = sorted({round(x[2], 2) for x in b} | {round(x[3], 2) for x in b})
        cu = [u for u in us if 0.2 < u < 119.8]
        cv = [v for v in vs if 0.2 < v < 119.8]
        print("  w %4.1f h %4.1f  cost_u %6.2f cost_v %6.2f -> %d cells, u cuts %s v cuts %s"
              % (w, h, (w + 2 * h) / 3, (2 * w + h) / 3, len(b), cu, cv))


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    mode = sys.argv[1]
    if mode == "square_plate":
        square_plate()
    elif mode == "variants":
        variants()
    elif mode == "two":
        two(float(sys.argv[2]) if len(sys.argv) > 2 else 40.0)
    elif mode == "one":
        w = float(sys.argv[2]) if len(sys.argv) > 2 else 20.0
        h = float(sys.argv[3]) if len(sys.argv) > 3 else 20.0
        run([(60.0, 30.0, w, h)])
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
