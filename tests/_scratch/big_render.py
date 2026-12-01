"""Render the NAUO1 desktop-build result: 21 M triangles out of the 522 MB GLB.

No matplotlib/PIL in this runtime, so the raster is done with numpy (orthographic
splat with a nearest-vertex z-buffer) and written as a PNG through zlib.
"""
import json
import struct
import sys
import zlib

import numpy as np

GLB = 'D:/moi_capture/_big/desk/parts/bd587f21ab0c1a059f4853570d4f31a510d1e5b289a91825b233953bfc03870f.glb'
OUT = 'D:/moi_capture/_big/nauo1_desk.png'

W, H = 1120, 1032
SS = 2                      # supersample factor
BG = np.array([248, 250, 252], np.float32)
LINE = (226, 232, 240)
BASE = np.array([0.44, 0.53, 0.63], np.float32)


def load_glb(path):
    with open(path, 'rb') as f:
        f.read(12)
        n, _ = struct.unpack('<II', f.read(8))
        js = json.loads(f.read(n).decode('utf-8'))
        m, _ = struct.unpack('<II', f.read(8))
        blob = f.read(m)
    out = {}
    for name in ('POSITION', 'NORMAL'):
        acc = js['accessors'][js['meshes'][0]['primitives'][0]['attributes'][name]]
        bv = js['bufferViews'][acc['bufferView']]
        off = bv.get('byteOffset', 0) + acc.get('byteOffset', 0)
        out[name] = np.frombuffer(blob, np.float32, acc['count'] * 3, off).reshape(-1, 3)
    return out['POSITION'], out['NORMAL']


def norm(v):
    return v / np.linalg.norm(v)


def tone(nor, light):
    """Per-vertex brightness: key light, then a sky term so the hull bottom is not black."""
    key = np.clip(nor @ light, 0, 1)
    sky = 0.5 + 0.5 * nor[:, 1]
    return 0.30 + 0.60 * key + 0.30 * sky


def render(pos, shade_v, eye, up, rect):
    """rect = (x0, y0, w, h) in final pixels; returns float RGB patch (h, w, 3)."""
    x0, y0, w, h = [int(v * SS) for v in rect]
    eye = norm(np.array(eye, float))
    right = norm(np.cross(up, eye))
    upv = np.cross(eye, right)

    u = pos @ right
    v = pos @ upv
    z = pos @ eye

    u0, u1 = np.percentile(u, 0.01), np.percentile(u, 99.99)
    v0, v1 = np.percentile(v, 0.01), np.percentile(v, 99.99)
    pad = 14 * SS
    s = min((w - 2 * pad) / (u1 - u0), (h - 2 * pad) / (v1 - v0))
    ox = x0 + (w - (u1 - u0) * s) / 2
    oy = y0 + (h - (v1 - v0) * s) / 2

    ix = (ox + (u - u0) * s).astype(np.int32)
    iy = (oy + (v1 - v) * s).astype(np.int32)
    ok = (ix >= x0) & (ix < x0 + w) & (iy >= y0) & (iy < y0 + h)
    ix, iy, zz, nn = ix[ok], iy[ok], z[ok], shade_v[ok]

    depth = np.full((h, w), -1e30, np.float32)
    shade = np.zeros((h, w), np.float32)
    lidx = (iy - y0) * w + (ix - x0)
    order = np.argsort(zz)                     # far -> near, last write wins
    lidx, nn, zz = lidx[order], nn[order], zz[order]
    depth.reshape(-1)[lidx] = zz
    shade.reshape(-1)[lidx] = nn

    hit = depth > -1e29
    # close pinholes left by the splat before shading
    for _ in range(2):
        nb = np.zeros_like(shade)
        cnt = np.zeros_like(shade)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                sl = (slice(max(0, dy), h + min(0, dy)), slice(max(0, dx), w + min(0, dx)))
                tl = (slice(max(0, -dy), h + min(0, -dy)), slice(max(0, -dx), w + min(0, -dx)))
                nb[sl] += shade[tl] * hit[tl]
                cnt[sl] += hit[tl]
        fill = (~hit) & (cnt > 0)
        shade[fill] = nb[fill] / cnt[fill]
        hit = hit | fill

    rgb = BASE[None, None, :] * shade[:, :, None]
    rgb = np.clip(rgb, 0, 1) * 255
    rgb[~hit] = BG

    # 2x2 box downsample for a clean silhouette
    rgb = rgb.reshape(h // SS, SS, w // SS, SS, 3).mean((1, 3))
    return rgb.astype(np.uint8)


def frame(canvas, x0, y0, w, h, color=LINE):
    canvas[y0:y0 + 1, x0:x0 + w] = color
    canvas[y0 + h - 1:y0 + h, x0:x0 + w] = color
    canvas[y0:y0 + h, x0:x0 + 1] = color
    canvas[y0:y0 + h, x0 + w - 1:x0 + w] = color


def png(path, rgb):
    h, w, _ = rgb.shape
    raw = b''.join(b'\x00' + rgb[y].tobytes() for y in range(h))

    def chunk(tag, data):
        c = tag + data
        return struct.pack('>I', len(data)) + c + struct.pack('>I', zlib.crc32(c) & 0xffffffff)

    body = (b'\x89PNG\r\n\x1a\n'
            + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw, 6))
            + chunk(b'IEND', b''))
    with open(path, 'wb') as f:
        f.write(body)


def main():
    pos, nor = load_glb(GLB)
    print('verts', pos.shape, flush=True)

    canvas = np.zeros((H, W, 3), np.uint8)
    canvas[:, :] = BG

    key = norm(np.array([-0.45, -0.55, 0.70]))
    fill = norm(np.array([0.55, -0.25, 0.35]))
    light = norm(key + 0.45 * fill)
    sh = tone(nor, light)

    # side elevation: horizontal = Z (153.9 m long), vertical = Y (44.5 m tall)
    canvas[132:424, 24:1096] = render(pos, sh, (-1, 0, 0), np.array([0., 1., 0.]),
                                      (24, 132, 1072, 292))
    frame(canvas, 24, 104, 1072, 320)

    # deck plan, seen from above: horizontal = Z, vertical = X
    canvas[464:616, 24:1096] = render(pos, sh, (0, -1, 0), np.array([1., 0., 0.]),
                                      (24, 464, 1072, 152))
    frame(canvas, 24, 436, 1072, 200)

    # bow close-up along the same axis as the elevation, to show the facets
    bow = (pos[:, 2] < 30) & (pos[:, 1] < 24)
    print('bow verts', int(bow.sum()), flush=True)
    canvas[672:974, 24:552] = render(pos[bow], sh[bow], (-1, 0.12, 0.10), np.array([0., 1., 0.]),
                                     (24, 672, 528, 302))
    frame(canvas, 24, 644, 528, 330)

    # the numbers panel is left empty here and lettered by annotate_big.ps1
    frame(canvas, 568, 644, 528, 330)

    png(OUT, canvas)
    print('wrote', OUT, canvas.shape, flush=True)


if __name__ == '__main__':
    main()
