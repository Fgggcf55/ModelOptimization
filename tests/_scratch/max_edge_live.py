"""Is the 125 mm surface cap live *anywhere* in MoI's export?

    python tests/_scratch/max_edge_live.py

06 124.5 leaves one question: the driver's +0x30 (MaxEdgeLength) is 125, and
`IwSurfaceTessDriver::TestAgainstTolerances` (0x180541890:290-304) compares the
node's 3D corner distances against it, yet face 23 exports 865 mm cells.

Two readings survive:
  A. the cap is live but short-circuited per node (`bVar11` curvature branch);
  B. the cap is 0 at runtime for the surface driver -- the 125 we fitted in
     06 120.2 belongs to the *curve* driver only.

Discriminator: a live cap bounds *every* leaf, so no exported n-gon may have a
3D side > 125 mm.  Read the whole oracle OBJ, measure every polygon's sides,
and report the size distribution plus how many polygons the cap would allow.

Marginal cells (a leaf is cut at a node corner, so trim-clipped polygons can be
smaller than their cell) are counted separately: a live cap shows a hard wall at
125 with a long tail below, a dead cap shows a mode far above 125.
"""
import math
import sys

OBJ = "D:/moi_capture/_oracle/hull4_moi.obj"

V = []
F = []
for line in open(OBJ):
    if line.startswith("v "):
        V.append([float(x) for x in line.split()[1:4]])
    elif line.startswith("f "):
        F.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
# MoI writes Z-up; the probes use Y-up (see ngon_lattice.py).
V = [(x, -z, y) for (x, y, z) in V]
print("MoI: %d verts %d polys" % (len(V), len(F)))

rows = []
for poly in F:
    pts = [V[i] for i in poly]
    n = len(pts)
    sides = []
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        sides.append(math.dist(a, b))
    # newell area
    ax = ay = az = 0.0
    for i in range(n):
        x1, y1, z1 = pts[i]
        x2, y2, z2 = pts[(i + 1) % n]
        ax += y1 * z2 - y2 * z1
        ay += z1 * x2 - z2 * x1
        az += x1 * y2 - x2 * y1
    area = 0.5 * math.sqrt(ax * ax + ay * ay + az * az)
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    zs = [p[2] for p in pts]
    diag = math.dist((min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs)))
    rows.append((n, max(sides), sorted(sides)[len(sides) // 2], area, diag))

print("polys %d, area %.4f m2 (OBJ is in mm)" % (len(rows), sum(r[3] for r in rows) * 1e-6))

print("\nmax-side histogram (mm):")
bins = [0, 125, 180, 250, 360, 500, 750, 1000, 1500, 2500, 1e9]
lab = ["<=125", "125-180", "180-250", "250-360", "360-500",
       "500-750", "750-1000", "1000-1500", "1500-2500", ">2500"]
cnt = [0] * (len(bins) - 1)
for r in rows:
    s = r[1]
    for i in range(len(bins) - 1):
        if bins[i] < s <= bins[i + 1] or (i == 0 and s == 0):
            cnt[i] += 1
            break
for l, c in zip(lab, cnt):
    print("  %-10s %4d  %s" % (l, c, "#" * min(60, c)))

le125 = sum(1 for r in rows if r[1] <= 125)
le180 = sum(1 for r in rows if r[1] <= 180)
le250 = sum(1 for r in rows if r[1] <= 250)
print("\nmax side <= 125 mm : %d / %d" % (le125, len(rows)))
print("max side <= 180 mm : %d / %d" % (le180, len(rows)))
print("max side <= 250 mm : %d / %d" % (le250, len(rows)))

rows_sorted = sorted(rows, key=lambda r: r[1])
print("\nsmallest 8 (n, maxside mm, median mm, area m2, bbox diag mm):")
for r in rows_sorted[:8]:
    print("  %2d  %7.1f  %7.1f  %8.4f  %7.1f" % (r[0], r[1], r[2], r[3] * 1e-6, r[4]))
print("largest 8:")
for r in rows_sorted[-8:]:
    print("  %2d  %7.1f  %7.1f  %8.4f  %7.1f" % (r[0], r[1], r[2], r[3] * 1e-6, r[4]))

med = sorted(r[1] for r in rows)[len(rows) // 2]
print("\nmedian max-side %.1f mm, median sqrt(area) %.1f mm"
      % (med * 1e3, math.sqrt(sorted(r[3] for r in rows)[len(rows) // 2]) * 1e3))
