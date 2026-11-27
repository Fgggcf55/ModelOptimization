"""Opening centres of MoI's planar layer: rows, columns, and the cut levels."""

from __future__ import annotations

import collections
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wire_diff import read, weld  # noqa: E402

PATH = "D:/moi_capture/batch_rerun/05_前插模块蜂窝板.obj"
AXIS, LEVEL, TOL = 1, 626.344, 0.05


def main():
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
    holes = [r for r in rings if 4 <= len(r) <= 10]
    print("holes", len(holes), "sizes", dict(sorted(collections.Counter(len(r) for r in holes).items())))

    centers = []
    for r in holes:
        p = verts[r]
        centers.append((float(p[:, 0].mean()), float(p[:, 2].mean()),
                        float(p[:, 0].min()), float(p[:, 0].max()),
                        float(p[:, 2].min()), float(p[:, 2].max())))
    rows = collections.Counter(round(c[1], 1) for c in centers)
    print("row centres (Z -> count):", dict(sorted(rows.items())))
    cols = sorted({round(c[0], 1) for c in centers})
    print("column centres:", cols)
    print("column spacing:", sorted({round(b - a, 3) for a, b in zip(cols, cols[1:])}))

    per_row = collections.defaultdict(list)
    for c in centers:
        per_row[round(c[1], 1)].append(round(c[0], 1))
    for z, xs in sorted(per_row.items()):
        xs.sort()
        print("  row Z=%.1f  %d holes  X %.1f..%.1f  first xs %s" % (z, len(xs), xs[0], xs[-1], xs[:4]))

    sample = [c for c in centers if abs(c[1] - 80.2) < 0.2]
    if sample:
        c = sample[0]
        print("\nsample hole: cx %.3f cz %.3f  X %.3f..%.3f  Z %.3f..%.3f"
              % (c[0], c[1], c[2], c[3], c[4], c[5]))


if __name__ == "__main__":
    main()
