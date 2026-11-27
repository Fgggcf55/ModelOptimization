"""Per-face signature of MoI's planar layer: bbox, area, which halves it owns."""

from __future__ import annotations

import collections
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wire_diff import read, weld  # noqa: E402

PATH = "D:/moi_capture/batch_rerun/05_前插模块蜂窝板.obj"
AXIS, LEVEL, TOL = 1, 626.344, 0.05


def layer():
    verts, faces = read(PATH)
    verts, faces = weld(verts, faces)
    keep = []
    for i, f in enumerate(faces):
        p = verts[f]
        n = np.cross(p[1] - p[0], p[2] - p[0])
        nn = np.linalg.norm(n)
        if nn <= 1e-12 or abs(n[AXIS] / nn) < 0.98:
            continue
        if abs(float(p[:, AXIS].mean()) - LEVEL) > TOL:
            continue
        keep.append(i)
    uses = collections.defaultdict(list)
    for i in keep:
        r = list(faces[i])
        for a, b in zip(r, r[1:] + r[:1]):
            uses[(min(a, b), max(a, b))].append(i)
    border = [k for k, v in uses.items() if len(v) == 1]
    nxt = collections.defaultdict(list)
    for a, b in border:
        nxt[a].append(b)
        nxt[b].append(a)
    seen = set()
    rings = []
    for s in list(nxt):
        if s in seen:
            continue
        ring = [s]
        seen.add(s)
        cur, prev = s, None
        while True:
            st = [v for v in nxt[cur] if v != prev]
            if not st:
                break
            nv = st[0]
            if nv == s:
                break
            ring.append(nv)
            seen.add(nv)
            prev, cur = cur, nv
        if len(ring) >= 3:
            rings.append(ring)
    rings.sort(key=len, reverse=True)
    return verts, faces, keep, rings


def main():
    verts, faces, keep, rings = layer()
    holes = [r for r in rings if 4 <= len(r) <= 10]
    hole_of = {}
    level = {}
    for i, r in enumerate(holes):
        p = verts[r]
        level[i] = float(p[:, 2].mean())
        for v in r:
            hole_of[v] = i
    levels = sorted(level.values())

    rows = []
    for i in keep:
        ring = list(faces[i])
        p = verts[ring]
        z0, z1 = float(p[:, 2].min()), float(p[:, 2].max())
        x0, x1 = float(p[:, 0].min()), float(p[:, 0].max())
        arc = collections.Counter()
        for v in ring:
            h = hole_of.get(v)
            if h is None:
                continue
            arc[(h, "up" if verts[v][2] > level[h] + 1e-6 else
                 "lo" if verts[v][2] < level[h] - 1e-6 else "eq")] += 1
        owned = collections.Counter()
        for (h, side), n in arc.items():
            owned[h] = max(owned[h], n)
        rows.append((len(ring), x0, x1, z0, z1, len(owned), sum(owned.values())))
    rows.sort(key=lambda r: (round(r[3], 1), r[1]))
    print("sides  Xmin    Xmax     Zmin    Zmax   holes  arcpts")
    for r in rows:
        print("%5d %8.2f %8.2f %8.2f %8.2f %6d %6d" % r)
    print("\nface count", len(rows))
    print("Z spans:", collections.Counter((round(r[3], 1), round(r[4], 1)) for r in rows))


if __name__ == "__main__":
    main()
