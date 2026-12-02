"""Per-object statistics of a MoI OBJ export, to read its meshing rule.

    python tests/_scratch/moi_obj_stats.py file.obj
"""
import sys
from collections import Counter

import numpy as np


def read(path):
    verts, objs, cur = [], [], None
    with open(path, "r", encoding="utf-8", errors="ignore") as h:
        for line in h:
            if line.startswith("v "):
                verts.append([float(x) for x in line.split()[1:4]])
            elif line.startswith("o "):
                cur = [line[2:].strip(), [], []]
                objs.append(cur)
            elif line.startswith("f ") and cur is not None:
                idx = [int(t.split("/")[0]) for t in line.split()[1:]]
                cur[1].append(idx)
    return np.array(verts), objs


def main(path):
    verts, objs = read(path)
    print("%-34s %6s %6s %6s %8s %8s %8s" % ("object", "V", "F", "tri", "area", "V-F", "sides"))
    total = Counter()
    sums = [0, 0, 0, 0.0]
    for name, faces, _ in objs:
        keep = sorted({i for f in faces for i in f})
        remap = {v: k for k, v in enumerate(keep)}
        p = verts[[v - 1 for v in keep]]
        tris, area = [], 0.0
        sides = Counter()
        for f in faces:
            q = p[[remap[v] for v in f]]
            sides[len(q)] += 1
            for k in range(1, len(q) - 1):
                a, b, c = q[0], q[k], q[k + 1]
                area += 0.5 * np.linalg.norm(np.cross(b - a, c - a))
                tris.append((q[0], q[k], q[k + 1]))
        print("%-34s %6d %6d %6d %8.2f %8d %8s"
              % (name[-12:], len(p), len(faces), len(tris), area,
                 len(p) - len(faces), dict(sides)))
        total.update(sides)
        sums[0] += len(p)
        sums[1] += len(faces)
        sums[2] += len(tris)
        sums[3] += area
    print("%-34s %6d %6d %6d %8.2f" % ("TOTAL", *sums[:3], sums[3]))
    print("sides:", dict(total))


if __name__ == "__main__":
    main(sys.argv[1])
