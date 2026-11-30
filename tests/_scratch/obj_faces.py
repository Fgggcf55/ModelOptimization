"""The vertex sequence of each cell in the reference OBJ.

Every cell MoI exports is a polygon whose vertex list starts at some corner and
runs some way round.  That list is the child's edge array as MoI built it, so the
first vertex says which edge the child leads with, and the direction says which
way it is walked.  Reading this is cheaper than guessing layouts.

    python tests/_scratch/obj_faces.py "D:/moi_capture/batch_rerun/04_后面板.obj"
"""
import sys

import numpy as np


def read(path):
    verts, faces = [], []
    with open(path, "r", errors="replace") as fh:
        for line in fh:
            if line.startswith("v "):
                p = line.split()
                verts.append([float(p[1]), float(p[2]), float(p[3])])
            elif line.startswith("f "):
                idx = [int(t.split("/")[0]) - 1 for t in line.split()[1:]]
                faces.append(idx)
    return np.asarray(verts, float), faces


def main():
    path = sys.argv[1]
    verts, faces = read(path)
    # the paved face is the plane whose polygons span the part's full width
    axis = int(np.argmin(np.ptp(verts, axis=0)))
    levels = {}
    for k, f in enumerate(faces):
        z = round(float(np.mean(verts[f, axis])), 3)
        levels.setdefault(z, []).append(k)
    ax0, ay0 = [a for a in range(3) if a != axis]

    def covered(z):
        total = 0.0
        for k in levels[z]:
            p = verts[faces[k]]
            a = 0.0
            for i in range(len(p)):
                u, v = p[i], p[(i + 1) % len(p)]
                a += u[ax0] * v[ay0] - v[ax0] * u[ay0]
            total += abs(a) * 0.5
        return total

    level = max(levels, key=covered)
    keep = levels[level]
    print("%s: %d faces, plane %s=%.3f, %d polygons here"
          % (path.split("/")[-1], len(faces), "xyz"[axis], level, len(keep)))
    plane_axes = [a for a in range(3) if a != axis]
    ax, ay = plane_axes
    allp = verts[[i for f in faces for i in f]]
    x0, y0 = float(allp[:, ax].min()), float(allp[:, ay].min())
    for n, k in enumerate(keep):
        f = faces[k]
        p = verts[f]
        ring = [(round(float(q[ax] - x0), 2), round(float(q[ay] - y0), 2)) for q in p]
        x1, x2 = min(q[0] for q in ring), max(q[0] for q in ring)
        y1, y2 = min(q[1] for q in ring), max(q[1] for q in ring)
        # signed area tells the winding; the first edge says where the walk starts
        a = 0.0
        for i in range(len(ring)):
            u, v = ring[i], ring[(i + 1) % len(ring)]
            a += u[0] * v[1] - v[0] * u[1]
        first = ring[0]
        nxt = ring[1]
        where = ("corner" if first[0] in (x1, x2) and first[1] in (y1, y2)
                 else ("bottom" if first[1] == y1 else
                       "top" if first[1] == y2 else
                       "left" if first[0] == x1 else
                       "right" if first[0] == x2 else "interior"))
        step = ("+x" if nxt[0] > first[0] else "-x" if nxt[0] < first[0]
                else "+y" if nxt[1] > first[1] else "-y")
        print("  %2d  u %6.1f..%6.1f  v %5.1f..%5.1f  %2d pts  %s  starts %s (%.1f,%.1f) -> %s"
              % (n, x1, x2, y1, y2, len(ring),
                 "CCW" if a > 0 else "CW ", where, first[0], first[1], step))
        print("       %s" % " ".join("%.0f,%.0f" % q for q in ring))


if __name__ == "__main__":
    main()
