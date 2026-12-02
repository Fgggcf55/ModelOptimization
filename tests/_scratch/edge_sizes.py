"""Edge-length and cell-size distribution of a mesh, as polygons.

    ./runtime/python.exe tests/_scratch/edge_sizes.py a.obj [b.obj]
"""
import sys
from collections import Counter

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


def main(path):
    verts, objs = read(path)
    edges = Counter()
    diag = []
    n = 0
    for name, faces in objs:
        for f in faces:
            q = verts[[v - 1 for v in f]]
            for k in range(len(q)):
                a, b = q[k], q[(k + 1) % len(q)]
                d = round(float(np.linalg.norm(b - a)) * 10.0) / 10.0
                edges[d] += 1
            if len(q) > 2:
                diag.append(float(np.ptp(q, axis=0).max()))
            n += 1
    keys = np.array(sorted(edges))
    vals = np.array([edges[k] for k in keys])
    cum = np.cumsum(vals) / vals.sum()
    print("%s  faces %d  verts %d" % (path.rsplit("/", 1)[-1], n, len(verts)))
    for p in (0, 1, 5, 10, 25, 50, 75, 90, 99, 100):
        k = keys[np.searchsorted(cum, p / 100.0)]
        print("  edge p%-3d %8.2f mm" % (p, k))
    diag = np.array(diag)
    print("  cell span p10 %.1f  p50 %.1f  p90 %.1f mm"
          % tuple(np.percentile(diag, [10, 50, 90])))


if __name__ == "__main__":
    for p in sys.argv[1:]:
        main(p)
