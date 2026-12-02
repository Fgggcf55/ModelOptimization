"""Render the archived hull4 part 11: source CAD tessellation vs the paved mesh.

No matplotlib/PIL in the runtime, so the raster is a numpy orthographic splat with
a z-buffer, written out through zlib.  Labels are added afterwards by the caller.

    ./runtime/python.exe tests/_scratch/render11.py
"""
import json
import struct
import sys
import zlib
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
OUT = HERE / "_out"

CT = {5120: ('b', 1), 5121: ('B', 1), 5122: ('h', 2), 5123: ('H', 2),
      5125: ('I', 4), 5126: ('f', 4)}
NC = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}


def read_glb(path):
    raw = Path(path).read_bytes()
    _, _, length = struct.unpack_from('<4sII', raw, 0)
    off, js, blob = 12, None, None
    while off < length:
        clen, ctype = struct.unpack_from('<II', raw, off)
        data = raw[off + 8: off + 8 + clen]
        if ctype == 0x4E4F534A:
            js = json.loads(data.decode('utf-8'))
        elif ctype == 0x004E4942:
            blob = data
        off += 8 + clen + ((4 - clen % 4) % 4 if clen % 4 else 0)
    return js, blob


def accessor(js, blob, index):
    a = js['accessors'][index]
    fmt, size = CT[a['componentType']]
    n = NC[a['type']]
    dt = np.dtype(fmt).newbyteorder('<')
    if 'bufferView' not in a:
        return np.zeros((a['count'], n), dt)
    bv = js['bufferViews'][a['bufferView']]
    base = bv.get('byteOffset', 0) + a.get('byteOffset', 0)
    stride = bv.get('byteStride') or n * size
    count = a['count']
    if stride == n * size:
        return np.frombuffer(blob, dt, count * n, base).reshape(count, n)
    out = np.empty((count, n), dt)
    for k in range(n):
        out[:, k] = np.frombuffer(blob, dt, count, base + k * size)
    return out


def node_matrix(node):
    if 'matrix' in node:
        m = node['matrix']
        return np.array([[m[0], m[4], m[8], m[12]],
                         [m[1], m[5], m[9], m[13]],
                         [m[2], m[6], m[10], m[14]],
                         [m[3], m[7], m[11], m[15]]], np.float64)
    t = node.get('translation', [0, 0, 0])
    q = node.get('rotation', [0, 0, 0, 1])
    s = node.get('scale', [1, 1, 1])
    x, y, z, w = q
    m = np.eye(4)
    m[:3, :3] = [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                 [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                 [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]
    m[:3, :3] *= np.asarray(s)
    m[:3, 3] = t
    return m


def triangles(path):
    js, blob = read_glb(path)
    nodes = js.get('nodes', [])
    roots = set(range(len(nodes)))
    for n in nodes:
        roots.difference_update(n.get('children', []))
    parts = []

    def walk(i, parent):
        m = parent @ node_matrix(nodes[i])
        if 'mesh' in nodes[i]:
            for prim in js['meshes'][nodes[i]['mesh']].get('primitives', []):
                p = accessor(js, blob, prim['attributes']['POSITION']).astype(np.float64)
                p = p @ m[:3, :3].T + m[:3, 3]
                if 'indices' in prim:
                    t = accessor(js, blob, prim['indices']).reshape(-1, 3).astype(np.int64)
                else:
                    t = np.arange(len(p)).reshape(-1, 3)
                parts.append((p, t))
        for k in nodes[i].get('children', []):
            walk(k, m)

    for r in sorted(roots):
        walk(r, np.eye(4))
    if not parts:
        raise SystemExit('no mesh in %s' % path)
    pts, tris, base = [], [], 0
    for p, t in parts:
        pts.append(p)
        tris.append(t + base)
        base += len(p)
    pts = np.vstack(pts)
    tris = np.vstack(tris)
    # Weld identical vertex positions so edge lookups are per-location.
    key = np.round(pts, 6)
    _, first, inverse = np.unique(key, axis=0, return_index=True, return_inverse=True)
    keep = np.zeros(len(pts), bool)
    keep[first] = True
    remap = np.cumsum(keep) - 1
    pts = pts[first]
    tris = remap[inverse][tris.reshape(-1)].reshape(-1, 3)
    good = (tris[:, 0] != tris[:, 1]) & (tris[:, 1] != tris[:, 2]) & (tris[:, 2] != tris[:, 0])
    return pts, tris[good]


def setup(pts, tilt=16.0):
    lo, hi = pts.min(0), pts.max(0)
    c = (lo + hi) / 2
    w, v = np.linalg.eigh(np.cov((pts - c).T))
    axes = v[:, ::-1]
    if np.linalg.det(axes) < 0:
        axes[:, 2] *= -1
    t = np.deg2rad(tilt)
    rot = np.array([[np.cos(t), 0, np.sin(t)], [0, 1, 0], [-np.sin(t), 0, np.cos(t)]])
    q = ((pts - c) @ axes) @ rot.T
    return c, axes, rot, q


def project(pts, cam, X0, Y0, scale, W, H, ss=2):
    """scale = pixels per model unit (already supersampled); +Y goes up."""
    c, axes, rot, _ = cam
    q = ((pts - c) @ axes) @ rot.T
    px = (q[:, 0] - X0) * scale + W * ss / 2
    py = (Y0 - q[:, 1]) * scale + H * ss / 2
    return px, py, q[:, 2]


def shade_of(tris, pts, rot):
    n = np.cross(pts[tris[:, 1]] - pts[tris[:, 0]], pts[tris[:, 2]] - pts[tris[:, 0]])
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    n = n / np.maximum(ln, 1e-12)
    nv = n @ rot.T
    return nv


def splat(px, py, pz, tris, tri_cols, W, H, ss, zbuf, cbuf, crop):
    Wp, Hp = W * ss, H * ss
    a = np.stack([px[tris[:, 0]], py[tris[:, 0]], pz[tris[:, 0]]], 1)
    b = np.stack([px[tris[:, 1]], py[tris[:, 1]], pz[tris[:, 1]]], 1)
    cc = np.stack([px[tris[:, 2]], py[tris[:, 2]], pz[tris[:, 2]]], 1)
    area = np.abs((b[:, 0] - a[:, 0]) * (cc[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (cc[:, 0] - a[:, 0])) / 2
    keep = area > 0.15
    if crop is not None:
        lo, hi = crop
        keep &= (np.maximum.reduce([a[:, 0], b[:, 0], cc[:, 0]]) >= 0) & (np.minimum.reduce([a[:, 0], b[:, 0], cc[:, 0]]) <= Wp) & \
                (np.maximum.reduce([a[:, 1], b[:, 1], cc[:, 1]]) >= 0) & (np.minimum.reduce([a[:, 1], b[:, 1], cc[:, 1]]) <= Hp)
    a, b, cc = a[keep], b[keep], cc[keep]
    area = area[keep]
    cols = tri_cols[keep]
    m = np.clip(np.ceil(area * 1.1), 1, 260).astype(np.int64)
    total = 0
    for k in np.unique(m):
        total += int((m == k).sum()) * int(k)
    P = np.empty((total, 3), np.float32)
    C = np.empty((total, 3), np.float32)
    at = 0
    for k in np.unique(m):
        sel = m == k
        n = int(sel.sum())
        u = np.random.random((n, int(k)))
        v = np.random.random((n, int(k)))
        s = np.sqrt(u)
        g = (1 - s)[:, :, None] * a[sel][:, None, :] + \
            (s * (1 - v))[:, :, None] * b[sel][:, None, :] + \
            (s * v)[:, :, None] * cc[sel][:, None, :]
        g = g.reshape(-1, 3)
        P[at:at + n * k] = g
        C[at:at + n * k] = np.repeat(cols[sel], k, axis=0)
        at += n * k
    ix = P[:, 0].astype(np.int64)
    iy = P[:, 1].astype(np.int64)
    ok = (ix >= 0) & (ix < Wp) & (iy >= 0) & (iy < Hp)
    P, C, ix, iy = P[ok], C[ok], ix[ok], iy[ok]
    z = P[:, 2]
    idx = iy * Wp + ix
    order = np.lexsort((-z, idx))
    si = idx[order]
    first = np.empty(len(si), bool)
    first[0] = True
    np.not_equal(si[1:], si[:-1], out=first[1:])
    sel = order[first]
    zf = zbuf.reshape(-1)
    cf = cbuf.reshape(-1, 3)
    zf[idx[sel]] = z[sel]
    cf[idx[sel]] = C[sel]
    return P, idx


def edges_of(tris, nv):
    e = np.concatenate([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]])
    e = np.sort(e, axis=1)
    key = e[:, 0].astype(np.int64) * nv + e[:, 1]
    order = np.argsort(key, kind='stable')
    k = key[order]
    start = np.r_[0, np.nonzero(k[1:] != k[:-1])[0] + 1]
    count = np.diff(np.r_[start, len(k)])
    return e[order], order, start, count, k[start]


def feature_edges(pts, tris):
    nv = len(pts)
    nv3 = shade_of(tris, pts, np.eye(3))
    e, order, start, count, keys = edges_of(tris, nv)
    tri_of = order // 3
    # angle between the two triangles sharing an edge
    two = np.nonzero(count == 2)[0]
    t0 = tri_of[start[two]]
    t1 = tri_of[start[two] + 1]
    dot = np.abs(np.sum(nv3[t0] * nv3[t1], axis=1))
    ang = np.degrees(np.arccos(np.clip(dot, -1, 1)))
    strong = np.empty(len(two), bool)
    strong[:] = ang > 1.5
    keeper = count != 2
    return e[start], count, two, ang, strong, keeper


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    ident = int(sys.argv[1]) if len(sys.argv) > 1 else 11
    src = OUT / f'base{ident}.glb'
    var = OUT / f'var{ident}_ngons.glb'
    W, H, SS = 820, 780, 2

    ps, ts = triangles(src)
    pv, tv = triangles(var)
    cam = setup(ps)
    q = ((ps - cam[0]) @ cam[1]) @ cam[2].T
    X0 = (q[:, 0].min() + q[:, 0].max()) / 2
    Y0 = (q[:, 1].min() + q[:, 1].max()) / 2
    span_x, span_y = np.ptp(q[:, 0]), np.ptp(q[:, 1])
    scale = min(W * SS * 0.94 / max(span_x, 1e-9), H * SS * 0.94 / max(span_y, 1e-9))

    tiles = []
    for pts, tris in ((ps, ts), (pv, tv)):
        nv = shade_of(tris, pts, cam[2])
        front = nv[:, 2] > 0
        base = np.array([0.60, 0.655, 0.735], np.float32)
        L = np.array([-0.35, 0.42, 0.84], np.float64)
        L = L / np.linalg.norm(L)
        lam = np.clip(nv @ L, 0, 1)
        shade = (0.30 + 0.72 * lam).astype(np.float32)
        cols = (base[None, :] * shade[:, None]).copy()  # rgb
        cols = np.clip(cols, 0, 1)
        pxx, pyy, pzz = project(pts, cam, X0, Y0, scale, W, H, SS)
        zbuf = np.full((H * SS, W * SS), -1e30, np.float32)
        cbuf = np.full((H * SS, W * SS, 3), 1.0, np.float32)
        tri_ok = tris[front]
        splat(pxx, pyy, pzz, tri_ok, cols[front], W, H, SS, zbuf, cbuf, (0, 0))
        img = cbuf.reshape(H, SS, W, SS, 3).mean(axis=(1, 3))
        tiles.append(img)
        print('tile', len(tris), 'tris ok')

    gap = np.ones((H, 10, 3), np.float32)
    both = np.concatenate([tiles[0], gap, tiles[1]], axis=1)
    write_png(OUT / f'overview{ident}.png', both)


def write_png(path, img):
    a = np.clip(img, 0, 1)
    a = (a * 255 + 0.5).astype(np.uint8)
    h, w, _ = a.shape
    raw = b''.join(b'\x00' + a[y].tobytes() for y in range(h))
    def chunk(tag, data):
        return (struct.pack('>I', len(data)) + tag + data +
                struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff))
    png = b'\x89PNG\r\n\x1a\n'
    png += chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
    png += chunk(b'IDAT', zlib.compress(raw, 6))
    png += chunk(b'IEND', b'')
    Path(path).write_bytes(png)
    print('wrote', path, w, 'x', h)


if __name__ == '__main__':
    main()
