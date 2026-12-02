"""Look at one face's trim mesh: is it folded, or is it the same patch many times?"""
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
f = np.load(HERE / "_out" / "def5_zone.npz")
names = sorted({k[1:] for k in f.files if k[0] in "pt" and k[1:].isdigit()}, key=int)
zone = f["zone"]


def stats(p, t):
    c = p[t]
    n = np.cross(c[:, 1] - c[:, 0], c[:, 2] - c[:, 0])
    a = 0.5 * np.linalg.norm(n, axis=1)
    unit = n / np.maximum(np.linalg.norm(n, axis=1), 1e-30)[:, None]
    return a, unit, c.mean(1)


print("zone %s .. %s mm" % (np.round(zone[0], 1), np.round(zone[1], 1)))
for k in names:
    p, t = f["p" + k], f["t" + k]
    a, unit, cen = stats(p, t)
    c = p[t]
    inside = np.all((cen >= zone[0]) & (cen <= zone[1]), axis=1)
    if not inside.any():
        continue
    key = np.round(p[t], 4).reshape(len(t), -1)
    uniq = len(np.unique(key, axis=0))
    # projected area on the area-weighted mean normal
    mean_n = (unit * a[:, None]).sum(0)
    mean_n /= max(np.linalg.norm(mean_n), 1e-30)
    proj = float(np.abs((unit @ mean_n) * a).sum())
    edges = np.linalg.norm(
        np.stack([c[:, 1] - c[:, 0], c[:, 2] - c[:, 1], c[:, 0] - c[:, 2]], 1), axis=2)
    solid = a > 0
    print("\nface %-4s tris %5d (in zone %5d)  area %9.3f  proj %9.3f  dup-tri %d"
          % (k, len(t), int(inside.sum()), a.sum(), proj, len(t) - uniq))
    print("   edges mm: min %.4f p50 %.4f p90 %.4f max %.4f" % (
        edges.min(), *np.percentile(edges, [50, 90]), edges.max()))
    print("   normal spread: |mean| %.3f, max angle to mean %.1f deg" % (
        np.linalg.norm((unit * a[:, None]).sum(0) / max(a.sum(), 1e-30)),
        np.degrees(np.arccos(np.clip(unit @ mean_n, -1, 1))).max()))
    print("   area p50 %.4f p90 %.4f max %.4f  (big>1mm2: %d, >10mm2: %d)" % (
        *np.percentile(a[solid], [50, 90]), a.max(), int((a > 1).sum()), int((a > 10).sum())))
    # footprint in the plane perpendicular to mean_n
    v = p - cen[0]
    v = v - np.outer(v @ mean_n, mean_n)
    print("   in-plane extent %s" % np.array2string(np.ptp(v, axis=0), precision=2))
    print("   unique verts %d of %d" % (len(np.unique(np.round(p, 4), axis=0)), len(p)))
