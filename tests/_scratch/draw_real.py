"""真实件补面结果：顶视线框，整体 + 角部放大。"""
from __future__ import annotations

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
ROOT = Path(r"E:\Temp\plate17")
pos, tri, _m, _e, _n = mesh_edit.read_part(ROOT / "part.glb")
SPEC = {"origin": [0.0, 0.0, 0.005], "normal": [0, 0, -1], "u": [0, 1, 0],
        "half": [0.012, 0.012], "thickness": 1.8e-4}


def png(path, rgb):
    h, w, _ = rgb.shape
    raw = b"".join(b"\x00" + rgb[y].tobytes() for y in range(h))

    def chunk(tag, data):
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xffffffff)

    head = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head)
                           + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


out, faces, report = mesh_edit.rect_patch(pos, tri, SPEC)
start = len(faces) - report["patch_faces"]
patch = faces[start:]
print({k: report[k] for k in ("holes", "rim_points_before", "rim_points", "inner_faces",
                              "outer_faces", "patch_faces", "gap_vertices", "dropped_faces")})
print("boundary", mesh_edit._boundary(faces))


def render(name, tris, box, size=1000):
    sub = np.asarray(tris)
    lo = np.array(box[0], dtype=float)
    hi = np.array(box[1], dtype=float)
    scale = (1 - 2 * .06) * size / float(max(hi - lo))
    canvas = np.zeros((size, size, 3), dtype=np.uint8)
    canvas[:, :] = 255

    def project(p):
        q = (p[:2] - lo) * scale
        return q[0], size - 1 - q[1]

    def line(a, b, ink):
        steps = max(2, int(np.hypot(*(np.array(b) - np.array(a))) * 2))
        for k in range(steps + 1):
            t = k / steps
            xi = int(round(a[0] + (b[0] - a[0]) * t))
            yi = int(round(a[1] + (b[1] - a[1]) * t))
            if 0 <= xi < size and 0 <= yi < size:
                canvas[yi, xi] = ink

    for t in sub:
        for k in range(3):
            line(project(out[t[k]]), project(out[t[(k + 1) % 3]]), (25, 25, 25))
    for t in sub:
        for v in t:
            x, y = project(out[v])
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    xi, yi = int(round(x)) + dx, int(round(y)) + dy
                    if 0 <= xi < size and 0 <= yi < size:
                        canvas[yi, xi] = (200, 60, 60)
    path = OUT / f"{name}.png"
    png(path, canvas)
    print(name, path)
    return path


render("r_band", patch, ((0.0, 0.006), (0.017, 0.017)))
render("r_full", patch, ((-0.02, -0.02), (0.02, 0.02)))
render("r_corner", patch, ((0.0, 0.0), (0.016, 0.016)))
