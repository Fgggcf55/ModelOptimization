"""Does MoI's paving mirror?  A live experiment against MoI itself.

`08-` open question: the last six ties are 3:3 and two geometrically identical
fragments pick different sides, so the choice is not a function of the fragment
alone.  Before guessing at more state, ask MoI directly:

    mirror the part in u, export, mirror the cells back.

If the pattern comes back mirrored, the rule reads only relative geometry and
the 3:3 must come from something our model of the geometry is missing.  If it
does not, the rule is tied to how the edges were built -- entity order, edge
array order -- which is exactly what the A/B pair says.

    python tests/_scratch/oracle_mirror.py
"""
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

from OCP.STEPControl import STEPControl_Reader, STEPControl_Writer, STEPControl_AsIs  # noqa: E402
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform  # noqa: E402
from OCP.gp import gp_Trsf, gp_Ax2, gp_Ax1, gp_Pnt, gp_Dir, gp_Vec  # noqa: E402
from OCP.IFSelect import IFSelect_RetDone  # noqa: E402
from OCP.Bnd import Bnd_Box  # noqa: E402
from OCP.BRepBndLib import BRepBndLib  # noqa: E402

import moi_oracle2  # noqa: E402
from ring_match import plane_rings, simplify  # noqa: E402

SRC = "D:/moi_capture/p04.stp"
OUT_STP = "D:/moi_capture/_oracle/p04_x.stp"
OUT_OBJ = "D:/moi_capture/_oracle/p04_x.obj"
REF_OBJ = "D:/moi_capture/batch_rerun/04_后面板.obj"


def boxes_of(path, level, axis=1):
    rings = [simplify(r) for r in plane_rings(path, 1.0, level, axis)]
    out = [(float(q[:, 0].min()), float(q[:, 0].max()),
            float(q[:, 1].min()), float(q[:, 1].max()), q) for q in rings]
    if not out:
        return [], 0.0
    area = 0.0
    for b in out:
        p = b[4]
        x, y = p[:, 0], p[:, 1]
        area += 0.5 * abs(float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y)))
    x0 = min(b[0] for b in out)
    y0 = min(b[2] for b in out)
    return sorted((round(b[0] - x0, 2), round(b[1] - x0, 2),
                   round(b[2] - y0, 2), round(b[3] - y0, 2)) for b in out), area


def cells(path, level=None, axis=None):
    """Cell boxes on the paved plane, best of the three axes.

    The export re-origins the part and, with SwapAxes, may put the plate's plane
    on any of the three axes, so the plane is found by area rather than assumed.
    """
    if level is not None:
        return boxes_of(path, level, 1 if axis is None else axis)[0]
    pts = []
    for line in open(path, encoding="utf-8", errors="ignore"):
        if line.startswith("v "):
            pts.append([float(t) for t in line.split()[1:4]])
    arr = np.array(pts)
    best, out = -1.0, []
    for ax in ((0, 1, 2) if axis is None else (axis,)):
        for lv in {round(float(arr[:, ax].min()), 3), round(float(arr[:, ax].max()), 3)}:
            got, area = boxes_of(path, lv, ax)
            if area > best:
                best, out = area, got
    return out


def transform_step(kind):
    reader = STEPControl_Reader()
    if reader.ReadFile(SRC) != IFSelect_RetDone:
        raise SystemExit("cannot read " + SRC)
    reader.TransferRoots()
    shape = reader.OneShape()
    box = Bnd_Box()
    BRepBndLib.Add_s(shape, box)
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()
    xc, yc, zc = 0.5 * (xmin + xmax), 0.5 * (ymin + ymax), 0.5 * (zmin + zmax)
    trsf = gp_Trsf()
    if kind == "mirror":
        # reflection about the plane u = xc: flips handedness
        trsf.SetMirror(gp_Ax2(gp_Pnt(xc, 0.0, 0.0), gp_Dir(1.0, 0.0, 0.0)))
    elif kind == "mirror_v":
        # reflection about the plane v = zc: the other reflection
        trsf.SetMirror(gp_Ax2(gp_Pnt(0.0, 0.0, zc), gp_Dir(0.0, 0.0, 1.0)))
    elif kind == "rot180":
        # half turn about the face normal: keeps handedness, flips u and v
        trsf.SetRotation(gp_Ax1(gp_Pnt(xc, yc, zc), gp_Dir(0.0, 1.0, 0.0)),
                         3.141592653589793)
    elif kind == "shift":
        trsf.SetTranslation(gp_Vec(7.37, 0.0, -3.11))
    else:
        raise SystemExit("mode: mirror | rot180 | shift")
    moved = BRepBuilderAPI_Transform(shape, trsf, True).Shape()
    writer = STEPControl_Writer()
    writer.Transfer(moved, STEPControl_AsIs)
    writer.Write(OUT_STP)
    print("%s about (%.3f, %.3f) -> %s" % (kind, xc, zc, OUT_STP))


def main():
    kind = sys.argv[1] if len(sys.argv) > 1 else "mirror"
    ref = cells(REF_OBJ, 289.84)
    w = max(b[1] for b in ref)
    h = max(b[3] for b in ref)
    if kind == "mirror":
        want = sorted((round(w - b[1], 2), round(w - b[0], 2), b[2], b[3]) for b in ref)
    elif kind == "mirror_v":
        want = sorted((b[0], b[1], round(h - b[3], 2), round(h - b[2], 2)) for b in ref)
    elif kind == "rot180":
        want = sorted((round(w - b[1], 2), round(w - b[0], 2),
                       round(h - b[3], 2), round(h - b[2], 2)) for b in ref)
    else:                                   # a shift must leave the pattern alone
        want = ref
    transform_step(kind)
    moi_oracle2.run(OUT_STP, OUT_OBJ)
    got = cells(OUT_OBJ)
    print("reference %d cells, %s run %d cells" % (len(want), kind, len(got)))
    a, b = set(want), set(got)
    print("%s-identical: %s   off %d + %d" % (kind, a == b, len(a - b), len(b - a)))
    for q in sorted(a - b)[:8]:
        print("  want %s" % (q,))
    for q in sorted(b - a)[:8]:
        print("  got  %s" % (q,))


if __name__ == "__main__":
    main()
