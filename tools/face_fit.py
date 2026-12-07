"""Is the base cell a global millimetre width?  Test it with the faces n is known for.

    ./runtime/python.exe tools/face_fit.py [def]

Round 7 produced n per face offline.  Face 15/31 has n = 7 and its u-iso curve is
999.161 mm long, so its cell is 142.7 mm -- which is suspiciously close to a round
number.  If the other clean faces give the same cell width, the base grid is a
global step in millimetres and n is just ceil(length / step), which would be the
formula sections 126-152 could not find.  If they do not, the cell is face-dependent
and n comes from something else, and that negative result is worth as much.

Reports, per face and direction: n, arc length, cell width, total tangent turn
along the mid iso curve, and the knot span count.
"""
import argparse
import math
import pathlib
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests")
sys.path.insert(0, "tools")

from OCP.XCAFDoc import XCAFDoc_ShapeTool

import face_n as FN
from forgebridge import cad_cells as C, cad_source

STORE = "tests/runs/hull4/out/USSnathonjames01assem.glb.cad"


def curve_points(surf, bounds, axis, samples=400):
    try:
        curve, a, b = C._iso(surf, bounds, axis, 0.5)
    except Exception:  # noqa: BLE001
        return None
    if b <= a:
        return None
    return [curve.Value(float(a + (b - a) * i / samples)) for i in range(samples + 1)]


def turn_degrees(points):
    """Total tangent turn along a polyline, in degrees."""
    total = 0.0
    previous = None
    for i in range(1, len(points) - 1):
        p0 = points[i - 1]
        p1 = points[i]
        p2 = points[i + 1]
        ux = p1.X() - p0.X()
        uy = p1.Y() - p0.Y()
        uz = p1.Z() - p0.Z()
        vx = p2.X() - p1.X()
        vy = p2.Y() - p1.Y()
        vz = p2.Z() - p1.Z()
        n1 = math.sqrt(ux * ux + uy * uy + uz * uz)
        n2 = math.sqrt(vx * vx + vy * vy + vz * vz)
        if n1 <= 0 or n2 <= 0:
            continue
        cos = (ux * vx + uy * vy + uz * vz) / (n1 * n2)
        cos = max(-1.0, min(1.0, cos))
        total += math.degrees(math.acos(cos))
    return total


def knot_spans(surf, axis):
    if not hasattr(surf, "GetType"):
        return None
    kind = int(surf.GetType())
    if kind not in (5, 6):
        return None
    try:
        bs = surf.BSpline() if kind == 6 else surf.Bezier()
        nb = int(bs.NbUKnots() if axis == 0 else bs.NbVKnots())
        return nb - 1
    except Exception:  # noqa: BLE001
        return None


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("definition", nargs="?", type=int, default=9)
    ap.add_argument("--obj", default="tests/_scratch/_out/hull4_uc.obj")
    ap.add_argument("--owner", default="tests/_scratch/_out/moi_owner.json")
    ap.add_argument("--samples", type=int, default=4000)
    ap.add_argument("--tol", type=float, default=2e-3)
    ap.add_argument("--all", action="store_true", help="print every face, not only the clean fits")
    ns = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    _doc, label = cad_source.read_definition(pathlib.Path(STORE) / ("%d.xbf" % ns.definition))
    faces, _edges = C._faces(XCAFDoc_ShapeTool.GetShape_s(label), tolerant=True)
    uvs = FN.obj_uv(ns.obj, ns.owner)

    print("%-5s %-3s %4s %10s %9s %8s %7s" %
          ("face", "ax", "n", "arc mm", "cell mm", "turn deg", "spans"))
    rows = []
    for index, (surf, bounds, _rev, _loops, _sides) in enumerate(faces):
        if index not in uvs:
            continue
        us, vs = uvs[index]
        for axis, values in ((0, us), (1, vs)):
            if len(values) < 3:
                continue
            table = FN.arc_table(surf, bounds, axis, 0.5, ns.samples)
            if table is None:
                continue
            fractions = [FN.arc_at(table, v) for v in values]
            fractions = [f for f in fractions if f is not None]
            n, score = FN.fit_n(fractions, ns.tol)
            if not ns.all and (not n or score < 0.9):
                continue
            arc = table[2]
            points = curve_points(surf, bounds, axis)
            turn = turn_degrees(points) if points else float("nan")
            if not n:
                continue
            rows.append((index + 1, "uv"[axis], n, arc, arc / n, turn, knot_spans(surf, axis)))
            print("%-5d %-3s %4d %10.2f %9.2f %8.1f %7s"
                  % (index + 1, "uv"[axis], n, arc, arc / n, turn,
                     knot_spans(surf, axis)) + ("  arc/125=%.2f fit=%.0f%%" % (arc / 125.0, 100 * score) if ns.all else ""))
    if rows:
        cells = [r[4] for r in rows]
        print("\ncell width: min %.2f  max %.2f  mean %.2f  spread %.2fx"
              % (min(cells), max(cells), sum(cells) / len(cells), max(cells) / min(cells)))
        for label, step in (("125", 125.0), ("143", 142.74), ("853", 853.0)):
            worst = max(abs(r[3] / step - round(r[3] / step)) for r in rows)
            print("   vs step %-4s: worst residual %.3f cell(s)" % (label, worst))
    return 0


if __name__ == "__main__":
    sys.exit(main())


