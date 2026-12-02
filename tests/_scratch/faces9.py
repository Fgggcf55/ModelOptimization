"""Per-face grid counts of our paver beside MoI's mesh of the same 31 faces.

    ./runtime/python.exe tests/_scratch/faces9.py [angle]
"""
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))

from forgebridge import cad_cells as C  # noqa: E402

STORE = HERE.parent / "runs/hull4/out/USSnathonjames01assem.glb.cad"


def ours(ident, angle):
    from OCP.XCAFDoc import XCAFDoc_ShapeTool
    from forgebridge import cad_source

    doc, label = cad_source.read_definition(STORE / f"{ident}.xbf")
    shape = XCAFDoc_ShapeTool.GetShape_s(label)
    faces, edges = C._faces(shape, tolerant=True)
    counts, estimate = C._grid_counts(faces, edges, (angle, 0.0, 35.0), 240000, {})
    rows = []
    for i, (surf, bounds, reverse, loops, sides) in enumerate(faces):
        if sides:
            u, v = sides[2]["cells"], sides[0]["cells"]
        elif sides is None:
            u = v = sum(counts[k] for w in loops for k, _ in w)
        else:
            u = v = 0
        ty = surf.GetType() if hasattr(surf, "GetType") else -1
        rows.append((i + 1, int(ty), u, v, sides is None))
    return rows, estimate


def moi(path):
    verts, objs = [], []
    cur = None
    with open(path, encoding="utf-8", errors="ignore") as h:
        for line in h:
            if line.startswith("v "):
                verts.append([float(x) for x in line.split()[1:4]])
            elif line.startswith("o "):
                cur = [line[2:].strip(), []]
                objs.append(cur)
            elif line.startswith("f ") and cur is not None:
                cur[1].append([int(t.split("/")[0]) for t in line.split()[1:]])
    verts = np.array(verts)
    out = {}
    for name, fl in objs:
        idx = name.rsplit(".", 1)[-1]
        keep = sorted({i for f in fl for i in f})
        p = verts[[v - 1 for v in keep]]
        area = 0.0
        for f in fl:
            q = p[[{v: k for k, v in enumerate(keep)}[v] for v in f]]
            for k in range(1, len(q) - 1):
                area += 0.5 * np.linalg.norm(np.cross(q[k] - q[0], q[k + 1] - q[0]))
        out[int(idx)] = (len(keep), len(fl), area)
    return out


def main():
    angle = float(sys.argv[1]) if len(sys.argv) > 1 else 12.0
    rows, estimate = ours(9, angle)
    ref = moi("D:/moi_capture/_oracle/hull4_faces_moi.obj")
    print("%3s %2s %5s %5s %7s %6s %6s %8s %9s" %
          ("id", "ty", "u", "v", "oursV", "moiV", "moiF", "moiArea", "V ratio"))
    sv = sm = 0
    for i, ty, u, v, trim in rows:
        mv, mf, ma = ref.get(i, (0, 0, 0.0))
        mine = (u + 1) * (v + 1) if not trim else u + 1
        sv += mine
        sm += mv
        print("%3d %2d %5d %5d %7d %6d %6d %8.2f %9.2f"
              % (i, ty, u, v, mine, mv, mf, ma / 1e6, (mine / mv) if mv else 0.0))
    print("total oursV %d  moiV %d  ratio %.2f  estimate %d" % (sv, sm, sv / sm, estimate))


if __name__ == "__main__":
    main()
