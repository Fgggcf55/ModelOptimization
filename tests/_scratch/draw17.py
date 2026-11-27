"""把补面结果画成顶视线框图，确认没有多余斜线。"""
from __future__ import annotations

import math
import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import fblib as fb

sys.path.insert(0, str(fb.APP / "app"))

import numpy as np

from forgebridge import mesh_edit

OUT = Path(r"E:\Temp\shots17")
OUT.mkdir(parents=True, exist_ok=True)

CELL = 0.01
COUNT = 8


def grid_part(holes):
    xs = np.linspace(0, CELL * COUNT, COUNT + 1)
    grid = np.array([[x, y, 0.] for y in xs for x in xs])
    faces = []
    for row in range(COUNT):
        for col in range(COUNT):
            if (row, col) in holes:
                continue
            a = row * (COUNT + 1) + col
            b, c, d = a + 1, a + COUNT + 2, a + COUNT + 1
            faces.append((a, b, c))
            faces.append((a, c, d))
    return grid, np.asarray(faces, dtype=np.int64)


def slab(holes, depth=0.004):
    top, faces = grid_part(holes)
    n = len(top)
    bottom = top.copy()
    bottom[:, 2] = -depth
    pos = np.concatenate((top, bottom))
    walls = []
    for a, b in mesh_edit._subset_border(faces):
        a, b = int(a), int(b)
        walls.append((a, b, b + n))
        walls.append((a, b + n, a + n))
    tri = np.concatenate((faces, faces[:, ::-1] + n,
                          np.asarray(walls, dtype=np.int64).reshape(-1, 3)))
    return pos, tri


def washer(segments=36, radius=0.04, side=0.2, depth=0.005):
    angles = np.linspace(0, 2 * math.pi, segments, endpoint=False)
    ring = np.stack((np.cos(angles) * radius, np.sin(angles) * radius, np.zeros(segments)), axis=1)
    bottom = ring.copy()
    bottom[:, 2] = -depth
    half = side / 2.
    square_top = np.array([[-half, -half, 0.], [half, -half, 0.],
                           [half, half, 0.], [-half, half, 0.]])
    square_bottom = square_top.copy()
    square_bottom[:, 2] = -depth
    pos = np.concatenate((ring, bottom, square_top, square_bottom))
    uv = pos[:, :2]
    rim = list(range(segments))
    edge = [2 * segments + i for i in range(4)]
    cap, _ = mesh_edit._corner_fan(rim, edge, uv)
    index = {i: segments + i for i in range(segments)}
    for i in range(4):
        index[2 * segments + i] = 2 * segments + 4 + i
    faces = list(cap)
    for a, b, c in cap:
        faces.append((index[a], index[c], index[b]))
    for c in range(4):
        d = (c + 1) % 4
        faces.append((2 * segments + c, 2 * segments + 4 + c, 2 * segments + 4 + d))
        faces.append((2 * segments + c, 2 * segments + 4 + d, 2 * segments + d))
    for a in range(segments):
        b = (a + 1) % segments
        faces.append((a, segments + a, segments + b))
        faces.append((a, segments + b, b))
    return pos, np.asarray([f for f in faces if len(set(f)) == 3], dtype=np.int64)


# ------------------------------------------------------------------ raster
def png(path, rgb):
    h, w, _ = rgb.shape
    raw = b"".join(b"\x00" + rgb[y].tobytes() for y in range(h))

    def chunk(tag, data):
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xffffffff)

    head = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head)
                           + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def frame_of(points, size=900, margin=0.06):
    lo = points.min(axis=0)
    hi = points.max(axis=0)
    span = float(max(hi - lo))
    lo = (lo + hi) / 2 - span / 2
    scale = (1 - 2 * margin) * size / span
    return lo, scale, size


def draw(path, pos, faces, pick, extra=(), colour=(20, 20, 20), bg=(255, 255, 255)):
    """``pick`` selects which faces to draw; ``extra`` extra point pairs."""
    sub = faces[pick]
    flat = pos[sub][:, :, :2].reshape(-1, 2)
    lo, scale, size = frame_of(flat)
    canvas = np.zeros((size, size, 3), dtype=np.uint8)
    canvas[:, :] = bg

    def project(p):
        q = (p[:2] - lo) * scale
        return q[0], size - 1 - q[1]

    def line(a, b, ink):
        steps = max(2, int(np.hypot(*(np.array(b) - np.array(a))) * 2))
        for k in range(steps + 1):
            t = k / steps
            x = a[0] + (b[0] - a[0]) * t
            y = a[1] + (b[1] - a[1]) * t
            xi, yi = int(round(x)), int(round(y))
            if 0 <= xi < size and 0 <= yi < size:
                canvas[yi, xi] = ink

    light = (170, 190, 210)
    for tri in sub:
        for k in range(3):
            a = project(pos[tri[k]])
            b = project(pos[tri[(k + 1) % 3]])
            line(a, b, light)
    for tri in sub:
        for k in range(3):
            a = pos[tri[k]][:2]
            b = pos[tri[(k + 1) % 3]][:2]
            line(project(a), project(b), colour)
    for a, b in extra:
        line(project(a), project(b), (220, 30, 30))
    png(path, canvas)
    return path


def show(name, pos, tri, spec, note):
    out, faces, report = mesh_edit.rect_patch(pos, tri, spec)
    npatch = report["patch_faces"]
    start = len(faces) - npatch
    pick = np.zeros(len(faces), dtype=bool)
    pick[start:] = True
    keep = np.abs(out[:, 2]) < 1e-9          # 顶面
    pick &= keep[np.asarray(faces)].all(axis=1)
    path = OUT / f"{name}.png"
    draw(path, out, faces, pick)
    print(f"{name}: {path}  {note}")
    print("   report:", {k: report[k] for k in ('holes', 'rectangles', 'rim_points',
                                               'inner_faces', 'outer_faces',
                                               'patch_faces', 'flipped_faces')})
    print("   boundary:", mesh_edit._boundary(faces))
    return path


show("a_single", *washer(), {"origin": [0, 0, 0], "normal": [0, 0, 1], "u": [1, 0, 0],
                             "half": [.08, .08], "thickness": 1e-4}, "单孔 36 → 8 点")
show("b_two", *slab([(2, 2), (5, 5)]), {"origin": [.045, .045, 0], "normal": [0, 0, 1],
                                        "u": [1, 0, 0], "half": [.03, .03],
                                        "thickness": 1e-4}, "双孔 + 中线")
show("c_four", *slab([(1, 1), (6, 1), (1, 6), (6, 6)]),
     {"origin": [.04, .04, 0], "normal": [0, 0, 1], "u": [1, 0, 0],
      "half": [.033, .033], "thickness": 1e-4}, "四孔 + 十字中线")


def zoom(name, pos, tri, spec, box, size=900):
    out, faces, report = mesh_edit.rect_patch(pos, tri, spec)
    start = len(faces) - report["patch_faces"]
    pick = np.zeros(len(faces), dtype=bool)
    pick[start:] = True
    pick &= (np.abs(out[:, 2]) < 1e-9)[np.asarray(faces)].all(axis=1)
    sub = faces[pick]
    flat = out[sub][:, :, :2].reshape(-1, 2)
    lo = np.array(box[0], dtype=float)
    hi = np.array(box[1], dtype=float)
    scale = (1 - 2 * .06) * size / float(max(hi - lo))
    canvas = np.zeros((size, size, 3), dtype=np.uint8)
    canvas[:, :] = 255

    def project(p):
        q = (p[:2] - lo) * scale
        return q[0], size - 1 - q[1]

    def line(a, b):
        steps = max(2, int(np.hypot(*(np.array(b) - np.array(a))) * 2))
        for k in range(steps + 1):
            t = k / steps
            xi = int(round(a[0] + (b[0] - a[0]) * t))
            yi = int(round(a[1] + (b[1] - a[1]) * t))
            if 0 <= xi < size and 0 <= yi < size:
                canvas[yi, xi] = (20, 20, 20)

    for t in sub:
        for k in range(3):
            line(project(out[t[k]]), project(out[t[(k + 1) % 3]]))
    path = OUT / f"{name}.png"
    png(path, canvas)
    print(f"{name}: {path}")
    return path

ZOOM = r"E:/Temp/shots17"
show.__globals__  # keep
zoom("a_single_zoom_tl", *washer(), {"origin": [0, 0, 0], "normal": [0, 0, 1], "u": [1, 0, 0],
                                     "half": [.08, .08], "thickness": 1e-4},
     ((-0.092, 0.055), (-0.045, 0.092)))
zoom("a_single_zoom_top", *washer(), {"origin": [0, 0, 0], "normal": [0, 0, 1], "u": [1, 0, 0],
                                      "half": [.08, .08], "thickness": 1e-4},
     ((-0.02, 0.07), (0.02, 0.092)))
