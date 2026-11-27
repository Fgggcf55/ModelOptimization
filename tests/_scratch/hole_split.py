"""How MoI splits each opening: which cell owns which part of a hole ring."""

from __future__ import annotations

import collections
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wire_diff import read, weld  # noqa: E402


def plane_faces(verts, faces, axis, level, tol=0.05):
    out = []
    for index, face in enumerate(faces):
        pts = verts[face]
        n = np.cross(pts[1] - pts[0], pts[2] - pts[0])
        norm = np.linalg.norm(n)
        if norm <= 1e-12 or abs(n[axis] / norm) < 0.98:
            continue
        if abs(float(pts[:, axis].mean()) - level) > tol:
            continue
        out.append(index)
    return out


def main():
    path = sys.argv[1]
    axis = 1
    level = float(sys.argv[2]) if len(sys.argv) > 2 else 626.344

    verts, faces = read(path)
    if path.lower().endswith(".fbx"):
        verts = verts * 1000.0
        verts = verts[:, [0, 2, 1]] * np.array([1.0, 1.0, -1.0])
    verts, faces = weld(verts, faces)
    keep = plane_faces(verts, faces, axis, level)
    print("plane faces", len(keep))

    # every edge of the planar layer, with the faces that use it
    uses = collections.defaultdict(list)
    for index in keep:
        ring = list(faces[index])
        for a, b in zip(ring, ring[1:] + ring[:1]):
            uses[(min(a, b), max(a, b))].append(index)

    border = {k: v for k, v in uses.items() if len(v) == 1}
    print("border edges", len(border), " interior", len(uses) - len(border))

    # chain border edges into rings
    nxt = collections.defaultdict(list)
    for a, b in border:
        nxt[a].append(b)
        nxt[b].append(a)
    seen = set()
    rings = []
    for start in nxt:
        if start in seen:
            continue
        ring = [start]
        seen.add(start)
        cur, prev = start, None
        while True:
            step = [v for v in nxt[cur] if v != prev]
            if not step:
                break
            nxt_v = step[0]
            if nxt_v == start:
                break
            ring.append(nxt_v)
            seen.add(nxt_v)
            prev, cur = cur, nxt_v
        if len(ring) >= 3:
            rings.append(ring)
    rings.sort(key=len, reverse=True)
    print("rings", [len(r) for r in rings[:12]], "... total", len(rings))

    # vertex -> faces of the planar layer that touch it
    touch = collections.defaultdict(set)
    for index in keep:
        for v in list(faces[index]):
            touch[v].add(index)

    # report a few small rings (openings)
    small = [r for r in rings if 4 <= len(r) <= 10]
    print("small rings (openings)", len(small))
    hist = collections.Counter()
    for ring in small:
        owners = set()
        for v in ring:
            owners |= touch[v]
        hist[len(owners)] += 1
    print("cells touching one opening -> count:", dict(sorted(hist.items())))

    for ring in small[:4]:
        print("--- ring with", len(ring), "vertices")
        for v in ring:
            p = verts[v]
            print("    v%-6d (%9.3f,%9.3f)  cells %s"
                  % (v, p[0], p[2], sorted(touch[v])))


if __name__ == "__main__":
    main()
