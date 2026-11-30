"""Square plate, hole in the middle: a true tie, then the same part turned a quarter.

A 120 x 120 plate with a centred hole has two cuts of exactly equal cost, and
MoI picks one.  Turning the part a quarter about its thickness keeps the shape
identical, so whatever it picks now says which way the tie was broken:

  * still a cut at u = 60  -> the tie is broken by the world axes
  * a cut at v = 60        -> the tie is broken by the face's own parametric
                              axes (which turned with the part)

    python tests/_scratch/synth_rot.py
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import synth_probe as sp  # noqa: E402

from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform  # noqa: E402
from OCP.STEPControl import STEPControl_Writer, STEPControl_AsIs  # noqa: E402
from OCP.gp import gp_Trsf, gp_Ax1, gp_Pnt, gp_Dir  # noqa: E402
from OCP.Bnd import Bnd_Box  # noqa: E402
from OCP.BRepBndLib import BRepBndLib  # noqa: E402

import moi_oracle2  # noqa: E402
from oracle_mirror import cells  # noqa: E402

STP = "D:/moi_capture/_oracle/rot.stp"
OBJ = "D:/moi_capture/_oracle/rot.obj"


def quarter(shape, turns=1):
    trsf = gp_Trsf()
    trsf.SetRotation(gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 1.0, 0.0)),
                     90.0 * turns * 3.141592653589793 / 180.0)
    return BRepBuilderAPI_Transform(shape, trsf, True).Shape()


def sample(shape, tag):
    writer = STEPControl_Writer()
    writer.Transfer(shape, STEPControl_AsIs)
    writer.Write(STP)
    moi_oracle2.run(STP, OBJ)
    b = cells(OBJ)
    us = sorted({round(x[0], 1) for x in b} | {round(x[1], 1) for x in b})
    vs = sorted({round(x[2], 1) for x in b} | {round(x[3], 1) for x in b})
    w = us[-1]
    h = vs[-1]
    cu = [u for u in us if 0.4 < u < w - 0.4]
    cv = [v for v in vs if 0.4 < v < h - 0.4]
    print("%-22s %d cells, plate %.1f x %.1f, u cuts %s, v cuts %s -> %s"
          % (tag, len(b), w, h, cu, cv,
             "u" if cu and not cv else ("v" if cv and not cu else "?")))
    return cu, cv


def main():
    base = sp.plate([(60.0, 60.0, 20.0, 20.0)], 120.0, 120.0)
    sample(base, "as built")
    sample(quarter(base), "turned 90")
    sample(quarter(base, 2), "turned 180")
    sample(quarter(base, 3), "turned 270")


if __name__ == "__main__":
    main()
