"""Read a MoI export (OBJ, n-gon or triangle) and measure it against a rebuild.

    ./runtime/python.exe tests/_scratch/obj_compare.py C:/path/hull4.obj
"""
import sys
from collections import Counter
from pathlib import Path

import numpy as np


def read_obj(path):
    """Vertices and faces; a face is the tuple of vertex indices OBJ wrote."""
    verts, faces = [], []
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            if line.startswith("v "):
                parts = line.split()
                verts.append((float(parts[1]), float(parts[2]), float(parts[3])))
            elif line.startswith("f "):
                idx = []
                for token in line.split()[1:]:
                    head = token.split("/")[0]
                    if not head:
                        continue
                    i = int(head)
                    idx.append(i - 1 if i > 0 else len(verts) + i)
                if len(idx) >= 3:
                    faces.append(tuple(idx))
    return np.asarray(verts, np.float64), faces


def measure(verts, faces):
    sizes = Counter(len(f) for f in faces)
    area = 0.0
    for f in faces:
        p = verts[list(f)]
        if len(f) == 3:
            area += 0.5 * np.linalg.norm(np.cross(p[1] - p[0], p[2] - p[0]))
        else:
            c = p.mean(0)
            for i in range(len(f)):
                a, b = p[i], p[(i + 1) % len(f)]
                area += 0.5 * np.linalg.norm(np.cross(a - c, b - c))
    tris = sum(max(0, len(f) - 2) for f in faces)
    return dict(verts=len(verts), faces=len(faces), tris=tris, area=area,
                sides=dict(sorted(sizes.items())),
                lo=verts.min(0), hi=verts.max(0))


def main():
    for path in sys.argv[1:]:
        v, f = read_obj(path)
        m = measure(v, f)
        print("%s" % path)
        print("  verts %d  faces %d  (as triangles %d)  area %.6f"
              % (m["verts"], m["faces"], m["tris"], m["area"]))
        print("  sides %s" % m["sides"])
        print("  bbox %s .. %s" % (np.round(m["lo"], 3).tolist(), np.round(m["hi"], 3).tolist()))


if __name__ == "__main__":
    main()
