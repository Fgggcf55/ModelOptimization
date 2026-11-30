"""Scratch: does "one ray out of each opening extent" reproduce MoI's faces?

    pave_rays.py <plane_csv> <out.png> [step]

Reads the UV dump of one CAD plane (FB_DUMP_PLANE), fires a straight ray from
each opening's four extreme points along the two axis directions, stops each ray
at the first other opening or the outer boundary, then floods the free space and
paints every region it finds.  If the regions match the reference's faces, the
rule is the right one and only the exact implementation is left.
"""
import sys
from collections import deque

import numpy as np
from PySide6.QtGui import QGuiApplication, QImage, QPainter, QPen, QColor
from PySide6.QtCore import QPointF

path, out = sys.argv[1], sys.argv[2]
step = float(sys.argv[3]) if len(sys.argv) > 3 else 0.2

outer, holes, cur = [], [], []
for line in open(path, encoding='utf-8'):
    kind, a, b = line.strip().split(',')
    if kind == 'o':
        outer.append([float(a), float(b)])
    elif a == 'nan':
        if len(cur) > 2:
            holes.append(np.array(cur))
        cur = []
    else:
        cur.append([float(a), float(b)])
if len(cur) > 2:
    holes.append(np.array(cur))
outer = np.array(outer)
print('outer %d pts, %d holes, step %.2f' % (len(outer), len(holes), step))

lo = np.vstack([outer] + holes).min(0) - 2 * step
hi = np.vstack([outer] + holes).max(0) + 2 * step
nx = int(np.ceil((hi[0] - lo[0]) / step)) + 1
nz = int(np.ceil((hi[1] - lo[1]) / step)) + 1
free = np.ones((nz, nx), dtype=bool)


def to_cell(u, v):
    return int(round((v - lo[1]) / step)), int(round((u - lo[0]) / step))


def paint_ring(ring, value):
    """Fill a closed ring on the raster, one cell per crossed scanline."""
    pts = ring
    for k in range(len(pts)):
        a, b = pts[k], pts[(k + 1) % len(pts)]
        n = max(2, int(np.hypot(*(b - a)) / (step * 0.4)))
        for t in np.linspace(0, 1, n):
            p = a + t * (b - a)
            r, c = to_cell(p[0], p[1])
            if 0 <= r < nz and 0 <= c < nx:
                free[r, c] = value


for hole in holes:
    paint_ring(hole, False)

boxes = np.array([[h[:, 0].min(), h[:, 0].max(), h[:, 1].min(), h[:, 1].max()]
                  for h in holes])
centres = 0.5 * (boxes[:, :2] + boxes[:, 2:])

rays = []


def nearest(origin, direction, rings, skip=-1):
    """Smallest positive travel from origin to a crossing of any ring edge."""
    ox, oz = origin
    dx, dz = direction
    best = np.inf
    for k, ring in enumerate(rings):
        if k == skip:
            continue
        a = ring
        b = np.roll(ring, -1, axis=0)
        du = b[:, 0] - a[:, 0]
        dv = b[:, 1] - a[:, 1]
        if dx:
            # horizontal ray: v is fixed at oz, so solve each edge for that v
            ok = np.abs(dv) > 1e-12
            s = np.where(ok, (oz - a[:, 1]) / np.where(ok, dv, 1.0), -1.0)
            u = a[:, 0] + s * du
            t = (u - ox) / dx
            good = ok & (s >= -1e-9) & (s <= 1 + 1e-9) & (t > 1e-6)
        else:
            # vertical ray: u is fixed at ox, so solve each edge for that u
            ok = np.abs(du) > 1e-12
            s = np.where(ok, (ox - a[:, 0]) / np.where(ok, du, 1.0), -1.0)
            v = a[:, 1] + s * dv
            t = (v - oz) / dz
            good = ok & (s >= -1e-9) & (s <= 1 + 1e-9) & (t > 1e-6)
        if good.any():
            best = min(best, float(t[good].min()))
    return best


def first_hit(origin, direction, skip):
    best = nearest(origin, direction, holes, skip)
    return min(best, nearest(origin, direction, [outer]))


for k, hole in enumerate(holes):
    x0, x1, z0, z1 = boxes[k]
    cx, cz = centres[k]
    for start, direction in (((x0, cz), (0, 1)), ((x0, cz), (0, -1)),
                             ((x1, cz), (0, 1)), ((x1, cz), (0, -1)),
                             ((cx, z0), (1, 0)), ((cx, z0), (-1, 0)),
                             ((cx, z1), (1, 0)), ((cx, z1), (-1, 0))):
        d = first_hit(np.array(start, float), direction, k)
        if not np.isfinite(d) or d <= 0:
            continue
        end = (start[0] + direction[0] * d, start[1] + direction[1] * d)
        rays.append((start, end))

print('rays', len(rays))
for a, b in rays:
    length = np.hypot(b[0] - a[0], b[1] - a[1])
    n = max(2, int(length / (step * 0.4)))
    for t in np.linspace(0, 1, n):
        u = a[0] + t * (b[0] - a[0])
        v = a[1] + t * (b[1] - a[1])
        r, c = to_cell(u, v)
        if 0 <= r < nz and 0 <= c < nx:
            free[r, c] = False

label = np.full((nz, nx), -1, dtype=np.int32)
count = 0
for r in range(nz):
    for c in range(nx):
        if not free[r, c] or label[r, c] >= 0:
            continue
        queue = deque([(r, c)])
        label[r, c] = count
        while queue:
            y, x = queue.popleft()
            for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                yy, xx = y + dy, x + dx
                if 0 <= yy < nz and 0 <= xx < nx and free[yy, xx] and label[yy, xx] < 0:
                    label[yy, xx] = count
                    queue.append((yy, xx))
        count += 1
print('regions', count)

sizes = np.bincount(label[label >= 0])
big = [i for i in range(count) if sizes[i] > 4]
print('regions over 4 cells', len(big))

app = QGuiApplication.instance() or QGuiApplication([])
img = QImage(nx, nz, QImage.Format_RGB32)
img.fill(QColor(250, 250, 250))
for r in range(nz):
    for c in range(nx):
        lb = label[r, c]
        if lb < 0:
            img.setPixel(c, nz - 1 - r, QColor(255, 255, 255).rgb())
        elif sizes[lb] <= 4:
            img.setPixel(c, nz - 1 - r, QColor(60, 60, 60).rgb())
        else:
            img.setPixel(c, nz - 1 - r, QColor.fromHsvF((lb * 0.37) % 1.0, 0.4, 0.93).rgb())
img = img.scaled(int(nx * 5), int(nz * 5))
img.save(out)
print('wrote', out)
