import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fbx_tools import FBX

run = Path(r"D:\三库\开发库\Moi控制\_fbtest\runs\t08-plate_holes")
fbx = FBX(run / "out.fbx")
geo = fbx.geometry()[0]
verts = geo.first("Vertices").props[0]
points = [tuple(verts[i:i + 3]) for i in range(0, len(verts), 3)]
polys = fbx.polygons(geo)[0]
print("points:", len(points), "polys:", len(polys), Counter(len(p) for p in polys))

# glTF is Y-up: CAD (x, y, z_mm) -> (x, z, -y)
holes_cad = [(15, 15), (85, 15), (15, 45), (85, 45), (50, 30)]
holes = [(x / 1000.0, -y / 1000.0) for x, y in holes_cad]


def newell(pts):
    n = [0.0, 0.0, 0.0]
    for k in range(len(pts)):
        a, b = pts[k], pts[(k + 1) % len(pts)]
        n[0] += (a[1] - b[1]) * (a[2] + b[2])
        n[1] += (a[2] - b[2]) * (a[0] + b[0])
        n[2] += (a[0] - b[0]) * (a[1] + b[1])
    return n


def inside_xz(pts, px, pz):
    hit = False
    for k in range(len(pts)):
        x1, z1 = pts[k][0], pts[k][2]
        x2, z2 = pts[(k + 1) % len(pts)][0], pts[(k + 1) % len(pts)][2]
        if (z1 > pz) != (z2 > pz):
            xint = x1 + (pz - z1) * (x2 - x1) / (z2 - z1)
            if px < xint:
                hit = not hit
    return hit


caps = 0
hits = []
for pi, poly in enumerate(polys):
    pts = [points[i] for i in poly]
    n = newell(pts)
    mag = sum(c * c for c in n) ** 0.5
    if mag == 0:
        continue
    ny = abs(n[1] / mag)
    y = sum(p[1] for p in pts) / len(pts)
    if ny > 0.95:
        caps += 1
        for hx, hz in holes:
            if inside_xz(pts, hx, hz):
                hits.append((pi, len(poly), round(y, 6), (hx, hz)))
print("horizontal cap polygons:", caps)
print("cap polygons containing a hole centre:", hits)
print("cap polygon corners:", [(pi, len(polys[pi])) for pi in range(len(polys))
                               if abs(newell([points[i] for i in polys[pi]])[1]) > 0.9])
