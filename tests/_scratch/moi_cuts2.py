"""Where MoI puts the cuts inside one planar layer."""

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
    internal = [k for k, v in uses.items() if len(v) >= 2]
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
    return verts, faces, keep, internal, rings


def main():
    verts, faces, keep, internal, rings = layer()
    outer = verts[rings[0]]
    print("outer ring %d pts, bbox X %.3f..%.3f Z %.3f..%.3f"
          % (len(rings[0]), outer[:, 0].min(), outer[:, 0].max(), outer[:, 2].min(), outer[:, 2].max()))
    print("outer pts:", ", ".join("%.2f/%.2f" % (p[0], p[2]) for p in outer))
    print("\nopening ring %d pts:" % len(rings[3]))
    for p in verts[rings[3]]:
        print("   %9.3f %9.3f" % (p[0], p[2]))

    hist = collections.Counter()
    for a, b in internal:
        pa, pb = verts[a], verts[b]
        dx, dz = pb[0] - pa[0], pb[2] - pa[2]
        ln = float(np.hypot(dx, dz))
        ang = 0 if abs(dx) < 1e-6 else (90 if abs(dz) < 1e-6 else 45)
        hist[(ang, round(ln, 1))] += 1
    print("\n(orientation, length) -> count")
    for k, v in sorted(hist.items(), key=lambda kv: -kv[1])[:24]:
        print("   ", k, v)

    print("\nvertical segments (X const), grouped by Z span:")
    boxes = collections.Counter()
    for a, b in internal:
        pa, pb = verts[a], verts[b]
        if abs(pa[0] - pb[0]) > 1e-6 or abs(pa[2] - pb[2]) < 1e-6:
            continue
        lo, hi = sorted((pa[2], pb[2]))
        boxes[(round(lo, 1), round(hi, 1))] += 1
    for k, v in sorted(boxes.items(), key=lambda kv: -kv[1])[:20]:
        print("    Z %.1f -> %.1f : %d" % (k[0], k[1], v))

    print("\nhorizontal segments (Z const), grouped by Z and X span:")
    boxes = collections.Counter()
    for a, b in internal:
        pa, pb = verts[a], verts[b]
        if abs(pa[2] - pb[2]) > 1e-6 or abs(pa[0] - pb[0]) < 1e-6:
            continue
        lo, hi = sorted((pa[0], pb[0]))
        boxes[(round(pa[2], 1), round(hi - lo, 1))] += 1
    for k, v in sorted(boxes.items(), key=lambda kv: -kv[1])[:24]:
        print("    Z %.1f  len %.1f : %d" % (k[0], k[1], v))

    slanted = []
    for a, b in internal:
        pa, pb = verts[a], verts[b]
        if abs(pa[0] - pb[0]) < 1e-6 or abs(pa[2] - pb[2]) < 1e-6:
            continue
        slanted.append((a, b))
    print("\nslanted internal segments:", len(slanted))
    for a, b in slanted[:12]:
        pa, pb = verts[a], verts[b]
        print("    (%.2f,%.2f) -> (%.2f,%.2f)" % (pa[0], pa[2], pb[0], pb[2]))


if __name__ == "__main__":
    main()
