"""Control-net turn per column, for the three faces whose n is known and non-degenerate.

    ./runtime/python.exe tools/net_turn.py

Round 9 left one hypothesis: the angle criterion MoI applies is measured on the
control net (section 131), which magnifies geometry by 2-2.5x, so a ruled strip with
zero geometric turn can still need several columns.  This prints, for each of the
three samples whose n is clean:

  face 7-10  v  n = 5
  face 12    u  n = 8
  face 15/31 u  n = 7

the pole counts, the degrees, and the turning angle along the control polygon for
every span of the requested direction, taking the worst row.  If n is the number of
spans over the angle, or the span count itself, it shows here.
"""
import math
import pathlib
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests")

from OCP.XCAFDoc import XCAFDoc_ShapeTool

from forgebridge import cad_cells as C, cad_source

STORE = "tests/runs/hull4/out/USSnathonjames01assem.glb.cad"
SAMPLES = [(6, 1, 5, "7-10 v"), (6, 1, 5, "9 v"), (11, 0, 8, "12 u"),
           (14, 0, 7, "15 u"), (30, 0, 7, "31 u")]


def poles_of(bs):
    nu, nv = int(bs.NbUPoles()), int(bs.NbVPoles())
    return nu, nv, [[bs.Pole(i, j) for j in range(1, nv + 1)] for i in range(1, nu + 1)]


def spans_turn(rows, axis):
    """Turn along the control polygon in `axis`, per span, worst row."""
    out = []
    if axis == 0:
        lines = [[rows[i][j] for i in range(len(rows))] for j in range(len(rows[0]))]
    else:
        lines = rows
    for line in lines:
        turns = []
        for k in range(len(line) - 2):
            p0, p1, p2 = line[k], line[k + 1], line[k + 2]
            ax, ay, az = p1.X() - p0.X(), p1.Y() - p0.Y(), p1.Z() - p0.Z()
            bx, by, bz = p2.X() - p1.X(), p2.Y() - p1.Y(), p2.Z() - p1.Z()
            na = math.sqrt(ax * ax + ay * ay + az * az)
            nb = math.sqrt(bx * bx + by * by + bz * bz)
            if na <= 0 or nb <= 0:
                turns.append(0.0)
                continue
            cos = max(-1.0, min(1.0, (ax * bx + ay * by + az * bz) / (na * nb)))
            turns.append(math.degrees(math.acos(cos)))
        if not out or len(turns) > len(out):
            out = turns
        elif len(turns) == len(out):
            out = [max(a, b) for a, b in zip(out, turns)]
    return out


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    _doc, label = cad_source.read_definition(pathlib.Path(STORE) / "9.xbf")
    faces, _edges = C._faces(XCAFDoc_ShapeTool.GetShape_s(label), tolerant=True)
    for index, axis, n, name in SAMPLES:
        surf = faces[index][0]
        if not hasattr(surf, "GetType") or int(surf.GetType()) != 6:
            print("%-8s face %d is not a BSpline" % (name, index + 1))
            continue
        bs = surf.BSpline()
        nu, nv, rows = poles_of(bs)
        du, dv = int(bs.UDegree()), int(bs.VDegree())
        turns = spans_turn(rows, axis)
        over12 = sum(1 for t in turns if t > 12.0)
        over35 = sum(1 for t in turns if t > 35.0)
        print("%-8s face %2d n=%d | poles %dx%d deg %dx%d | spans %d | "
              "ctrl turn: %s"
              % (name, index + 1, n, nu, nv, du, dv, len(turns),
                 " ".join("%.1f" % t for t in turns[:12])))
        print("         spans over 12 deg: %d   over 35 deg: %d   max %.1f   sum %.1f"
              % (over12, over35, max(turns) if turns else 0, sum(turns)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
