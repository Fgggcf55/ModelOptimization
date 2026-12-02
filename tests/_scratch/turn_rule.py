"""Does MoI's per-direction count equal net signed normal turn over the angle?

For each face, measures along both parameter directions: the longest iso line's
length, its total unsigned turn and its net signed turn, then compares the rule
``ceil(|net| / angle)`` with the grid MoI actually produced.

    ./runtime/python.exe tests/_scratch/turn_rule.py
"""
import re
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))

from forgebridge import cad_cells as C  # noqa: E402

STORE = HERE.parent / "runs/hull4/out/USSnathonjames01assem.glb.cad"
MOI = "D:/moi_capture/_oracle/hull4_faces_moi.obj"


def moi_stats(path):
    objs, cur = {}, None
    with open(path, encoding="utf-8", errors="ignore") as h:
        for line in h:
            if line.startswith("o "):
                cur = int(re.search(r"(\d+)$", line.rstrip()).group(1))
                objs[cur] = [0, 0]
            elif line.startswith("v ") and cur is not None:
                objs[cur][0] += 1
            elif line.startswith("f ") and cur is not None:
                objs[cur][1] += 1
    return objs


def grid(v, f):
    d = v - f
    disc = d * d - 4 * f
    if disc < 0:
        return None
    s = int(round(disc ** 0.5))
    if s * s != disc:
        return None
    return int((d + s) // 2), int((d - s) // 2)


def measure(surf, bounds, axis, frac):
    curve, a, b = C._iso(surf, bounds, axis, frac)
    n = 64
    ts = C._parameters(curve, 2 * n, a, b)
    other = bounds[(1 - axis) * 2:(1 - axis) * 2 + 2]
    across = other[0] + frac * (other[1] - other[0])
    fixed = np.full_like(ts, across)
    try:
        p, nrm = C._surface_points(
            surf, ts if axis == 0 else fixed, fixed if axis == 0 else ts, False
        )
    except C.UnsupportedSurface:
        return None
    seg = np.diff(p, axis=0)
    length = float(np.linalg.norm(seg, axis=1).sum())
    unsigned = float(np.degrees(C._turn(nrm)).sum())
    net = 0.0
    for k in range(len(nrm) - 1):
        t = seg[k]
        tl = np.linalg.norm(t)
        if tl <= 1e-12:
            continue
        net += np.arctan2(np.dot(np.cross(nrm[k], nrm[k + 1]), t / tl),
                          np.dot(nrm[k], nrm[k + 1]))
    return length, unsigned, float(np.degrees(net))


def main():
    from OCP.XCAFDoc import XCAFDoc_ShapeTool
    from forgebridge import cad_source

    doc, label = cad_source.read_definition(STORE / "9.xbf")
    shape = XCAFDoc_ShapeTool.GetShape_s(label)
    faces, edges = C._faces(shape, tolerant=True)
    objs = moi_stats(MOI)
    angle = 12.0
    print("%3s %-27s %-27s %-10s %s"
          % ("id", "u: len / unsigned / net", "v: len / unsigned / net", "rule", "moi"))
    for i, (surf, bounds, reverse, loops, sides) in enumerate(faces):
        if not sides:
            continue
        v, f = objs.get(i + 1, (0, 0))
        mg = grid(v, f)
        cell = []
        for axis in (0, 1):
            best = None
            for frac in (0.0, 0.5, 1.0):
                m = measure(surf, bounds, axis, frac)
                if m and (best is None or m[0] > best[0]):
                    best = m
            cell.append(best)
        if None in cell:
            print("%3d  skipped (singular normal)" % (i + 1))
            continue
        pred = [max(1, int(np.ceil(abs(c[2]) / angle))) for c in cell]
        print("%3d u %7.1f %6.1f %7.1f  v %7.1f %6.1f %7.1f  %-10s %s"
              % (i + 1, cell[0][0], cell[0][1], cell[0][2],
                 cell[1][0], cell[1][1], cell[1][2], pred, mg))


if __name__ == "__main__":
    main()
