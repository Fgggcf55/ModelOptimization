import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fixtures as fx
from fbx_tools import FBX
from glb_tools import GLB

run = Path(r"D:\三库\开发库\Moi控制\_fbtest\runs\t08-plate_holes")
fbx = FBX(run / "out.fbx")
geo = fbx.geometry()[0]
verts = geo.first("Vertices").props[0]
points = [tuple(verts[i:i + 3]) for i in range(0, len(verts), 3)]
polys = fbx.polygons(geo)[0]
print("control points:", len(points), "polygons:", len(polys))
print("side histogram:", Counter(len(p) for p in polys))

holes = [(0.015, 0.015), (0.085, 0.015), (0.015, 0.045), (0.085, 0.045), (0.050, 0.030)]


def inside(poly_pts, pt):
    """even-odd test in the polygon plane, projected on the dominant normal axis"""
    import math

    n = [0.0, 0.0, 0.0]
    for k in range(len(poly_pts)):
        a, b = poly_pts[k], poly_pts[(k + 1) % len(poly_pts)]
        n[0] += (a[1] - b[1]) * (a[2] + b[2])
        n[1] += (a[2] - b[2]) * (a[0] + b[0])
        n[2] += (a[0] - b[0]) * (a[1] + b[1])
    axis = max(range(3), key=lambda i: abs(n[i]))
    keep = [i for i in range(3) if i != axis]
    px, py = pt[keep[0]], pt[keep[1]]
    hit = False
    for k in range(len(poly_pts)):
        x1, y1 = poly_pts[k][keep[0]], poly_pts[k][keep[1]]
        x2, y2 = poly_pts[(k + 1) % len(poly_pts)][keep[0]], poly_pts[(k + 1) % len(poly_pts)][keep[1]]
        if (y1 > py) != (y2 > py):
            xint = x1 + (py - y1) * (x2 - x1) / (y2 - y1)
            if px < xint:
                hit = not hit
    return hit


hits = 0
for pi, poly in enumerate(polys):
    pts = [points[i] for i in poly]
    for hx, hy in holes:
        # test at both z levels (plate is 0..0.005)
        for z in (0.0, 0.005):
            if inside(pts, (hx, hy, z)):
                print(f"  polygon {pi} ({len(poly)} corners) covers hole ({hx},{hy}) at z={z}")
                hits += 1
                break
print("hole coverage hits:", hits)

# total polygon bounding extent
import math

lo = [min(p[a] for p in points) for a in range(3)]
hi = [max(p[a] for p in points) for a in range(3)]
print("bounds:", [round(v, 5) for v in lo], [round(v, 5) for v in hi])
