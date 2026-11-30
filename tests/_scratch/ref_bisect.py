"""Every opening must be bisected by one of the cuts.  Which one?"""
import sys
import numpy as np
sys.path.insert(0, "app"); sys.path.insert(0, "tests/_scratch")
from cut_model import HORIZONTALS, VERTICALS, face_loops

surf, (outer, holes, frame) = face_loops(288)
V = sorted(VERTICALS, key=lambda t: t[0])
H = sorted(HORIZONTALS, key=lambda t: t[0])
print("verticals", [round(u, 1) for u, _, _ in V])
print("horizontals", [round(v, 1) for v, _, _ in H])
print()
print("%3s %7s %7s %7s %7s %5s  %s" % ("#", "u0", "u1", "v0", "v1", "n", "bisected by"))
n_both = 0
for i, h in enumerate(holes):
    u0, u1, v0, v1 = h[:, 0].min(), h[:, 0].max(), h[:, 1].min(), h[:, 1].max()
    uc, vc = 0.5 * (u0 + u1), 0.5 * (v0 + v1)
    bv = [u for u, _, _ in V if u0 < u < u1]
    bh = [v for v, _, _ in H if v0 < v < v1]
    tag = []
    if bv:
        tag.append("u=%s" % ",".join("%.1f" % x for x in bv))
    if bh:
        tag.append("v=%s" % ",".join("%.1f" % x for x in bh))
    if bv and bh:
        n_both += 1
    print("%3d %7.2f %7.2f %7.2f %7.2f %5d  %s" % (i, u0, u1, v0, v1, len(h),
                                                   "  ".join(tag) or "-- none --"))
print("\nopenings bisected twice (both an upright and a flat line pass through): %d" % n_both)
