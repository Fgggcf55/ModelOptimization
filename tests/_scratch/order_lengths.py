"""Is the reference's cut order the order of increasing cut length?

The synthetic probes (section 26) say a lone hole is cut across the plate's
shorter dimension regardless of the hole's shape or position -- i.e. the score
cares how long the cut is.  If that were the whole story, the reference's own
fourteen lines should come out in increasing length.  This walks them in order
and prints the material each one removes.
"""
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")
import arc_recursion as ar  # noqa: E402
import primal_recursion as pr  # noqa: E402
from replay import REF_ORDER, apply_line  # noqa: E402


def inside(region, p):
    """Even-odd over every ring; the outer ring is the biggest one."""
    total = 0
    for ring in region:
        pts = ring["pts"]
        n = len(pts)
        hit = 0
        for k in range(n):
            a, b = pts[k], pts[(k + 1) % n]
            if (a[1] > p[1]) != (b[1] > p[1]):
                t = (p[1] - a[1]) / (b[1] - a[1])
                if p[0] < a[0] + t * (b[0] - a[0]):
                    hit += 1
        total += hit & 1
    return total % 2 == 1


def material(region, pos, axis):
    """Total length of the line that lies inside the region."""
    m = np.array([pos, 0.0]) if axis == "V" else np.array([0.0, pos])
    d = np.array([0.0, 1.0]) if axis == "V" else np.array([1.0, 0.0])
    ts = []
    for ring in region:
        pts = ring["pts"]
        n = len(pts)
        for k in range(n):
            a, b = pts[k], pts[(k + 1) % n]
            e = b - a
            den = d[0] * e[1] - d[1] * e[0]
            if abs(den) < 1e-12:
                continue
            w = a - m
            t = (w[0] * e[1] - w[1] * e[0]) / den
            s = (w[0] * d[1] - w[1] * d[0]) / den
            if -1e-9 <= s <= 1.0 + 1e-9:
                ts.append(t)
    ts.sort()
    total = 0.0
    for i in range(len(ts) - 1):
        mid = 0.5 * (ts[i] + ts[i + 1])
        if ts[i + 1] - ts[i] < 1e-9:
            continue
        if inside(region, m + mid * d):
            total += ts[i + 1] - ts[i]
    return total


def main():
    regions = [ar.load(288)]
    print("%3s %-5s %8s %9s %9s" % ("#", "line", "position", "material", "regions"))
    prev = None
    mono = True
    for k, (pos, axis) in enumerate(REF_ORDER, 1):
        total = 0.0
        for r in regions:
            if len(r) > 1:
                total += material(r, pos, axis)
        print("%3d %-5s %8.2f %9.2f %9d" % (k, axis, pos, total, len(regions)))
        if prev is not None and total < prev - 1e-6:
            mono = False
            print("      ^ shorter than the cut before it")
        prev = total
        apply_line(regions, pos, axis)
    print("increasing all the way: %s" % mono)


if __name__ == "__main__":
    main()
