"""Per-object cell shape of a MoI export: edge lengths and the grid it implies.

    ./runtime/python.exe tests/_scratch/moi_grid.py file.obj
"""
import sys

import numpy as np


def read(path):
    verts, objs, cur = [], [], None
    with open(path, encoding="utf-8", errors="ignore") as h:
        for line in h:
            if line.startswith("v "):
                verts.append([float(x) for x in line.split()[1:4]])
            elif line.startswith("o "):
                cur = [line[2:].strip(), []]
                objs.append(cur)
            elif line.startswith("f ") and cur is not None:
                cur[1].append([int(t.split("/")[0]) for t in line.split()[1:]])
    return np.array(verts), objs


def grid(v, f, sides):
    """(u, v) of an unmerged quad grid, or None."""
    if set(sides) != {4}:
        return None
    d = v - f
    disc = d * d - 4 * f
    if disc < 0:
        return None
    s = int(round(disc ** 0.5))
    if s * s != disc:
        return None
    a, b = (d + s) / 2, (d - s) / 2
    if a <= 0 or b <= 0:
        return None
    return int(round(a)), int(round(b))


def main(path):
    verts, objs = read(path)
    print("%4s %5s %5s %8s %8s %8s %8s  %-10s %s"
          % ("id", "V", "F", "area", "edge_lo", "edge_md", "edge_hi", "grid", "sides"))
    for name, faces in objs:
        idx = int(name.rsplit(".", 1)[-1])
        keep = sorted({i for f in faces for i in f})
        remap = {v: k for k, v in enumerate(keep)}
        p = verts[[v - 1 for v in keep]]
        area, e, sides = 0.0, [], {}
        for f in faces:
            q = p[[remap[v] for v in f]]
            sides[len(q)] = sides.get(len(q), 0) + 1
            for k in range(1, len(q) - 1):
                area += 0.5 * np.linalg.norm(np.cross(q[k] - q[0], q[k + 1] - q[0]))
            for k in range(len(q)):
                e.append(np.linalg.norm(q[(k + 1) % len(q)] - q[k]))
        e = np.array(e)
        print("%4d %5d %5d %8.4f %8.2f %8.2f %8.2f  %-10s %s"
              % (idx, len(p), len(faces), area / 1e6, e.min(), np.median(e), e.max(),
                 grid(len(p), len(faces), sides), sides))


if __name__ == "__main__":
    main(sys.argv[1])
