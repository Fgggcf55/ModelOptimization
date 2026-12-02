"""Render the archived hull4 part: source CAD tessellation vs the paved mesh.

numpy only (no matplotlib/PIL): triangles are scan-converted with a z-buffer, the
silhouette comes from depth discontinuities, and the optional wire pass draws the
feature edges that survive a depth test.  PNG is written through zlib.

    ./runtime/python.exe tests/_scratch/render11.py 11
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
    pts, tris, base = [], [], 0
    for p, t in parts:
        pts.append(p)
        tris.append(t + base)
        base += len(p)
    pts = np.vstack(pts)
    tris = np.vstack(tris)
    key = np.round(pts, 6)
    _, first, inverse = np.unique(key, axis=0, return_index=True, return_inverse=True)
    pts = pts[first]
    tris = inverse.ravel()[tris.reshape(-1)].reshape(-1, 3)
    good = (tris[:, 0] != tris[:, 1]) & (tris[:, 1] != tris[:, 2]) & (tris[:, 2] != tris[:, 0])
    return pts, tris[good]


def setup(pts, tilt=16.0):
    lo, hi = pts.min(0), pts.max(0)
    c = (lo + hi) / 2
    _, v = np.linalg.eigh(np.cov((pts - c).T))
    axes = v[:, ::-1]
    if np.linalg.det(axes) < 0:
        axes[:, 2] *= -1
    t = np.deg2rad(tilt)
    rot = np.array([[np.cos(t), 0, np.sin(t)], [0, 1, 0], [-np.sin(t), 0, np.cos(t)]])
    return c, axes, rot


def view(pts, cam):
    c, axes, rot = cam
    return ((pts - c) @ axes) @ rot.T


def project(q, X0, Y0, scale, Wp, Hp):
    return (q[:, 0] - X0) * scale + Wp / 2, (Y0 - q[:, 1]) * scale + Hp / 2, q[:, 2]


def raster(x, y, z, tris, cols, Wp, Hp, zbuf, cbuf):
    """Scan-convert triangles, one bucket of identical pixel-box sizes at a time."""
    tx, ty, tz = x[tris], y[tris], z[tris]
    xmin = np.floor(tx.min(1))
    xmax = np.ceil(tx.max(1)) - 1
    ymin = np.floor(ty.min(1))
    ymax = np.ceil(ty.max(1)) - 1
    keep = (xmax >= 0) & (xmin <= Wp - 1) & (ymax >= 0) & (ymin <= Hp - 1)
    xmin, xmax, ymin, ymax = (a[keep].astype(np.int64) for a in (xmin, xmax, ymin, ymax))
    tx, ty, tz, cols = tx[keep], ty[keep], tz[keep], cols[keep]
    xmin = np.clip(xmin, 0, Wp - 1)
    xmax = np.clip(xmax, 0, Wp - 1)
    ymin = np.clip(ymin, 0, Hp - 1)
    ymax = np.clip(ymax, 0, Hp - 1)
    w = xmax - xmin + 1
    h = ymax - ymin + 1
    den = (ty[:, 1] - ty[:, 2]) * (tx[:, 0] - tx[:, 2]) + (tx[:, 2] - tx[:, 1]) * (ty[:, 0] - ty[:, 2])
    ok = (w > 0) & (h > 0) & (w < 400) & (h < 400) & (np.abs(den) > 1e-12)
    tx, ty, tz, cols, w, h, xmin, ymin, den = (
        tx[ok], ty[ok], tz[ok], cols[ok], w[ok], h[ok], xmin[ok], ymin[ok], den[ok])

    x0, x1, x2 = tx[:, 0], tx[:, 1], tx[:, 2]
    y0, y1, y2 = ty[:, 0], ty[:, 1], ty[:, 2]
    z0, z1, z2 = tz[:, 0], tz[:, 1], tz[:, 2]
    acc_i, acc_z, acc_c = [], [], []
    key = w * 512 + h
    for k in np.unique(key):
        m = key == k
        n = int(m.sum())
        ww, hh = int(k // 512), int(k % 512)
        X = (xmin[m][:, None, None] + np.arange(ww)[None, None, :]).astype(np.float64) + 0.5
        Y = (ymin[m][:, None, None] + np.arange(hh)[None, :, None]).astype(np.float64) + 0.5
        X = np.broadcast_to(X, (n, hh, ww))
        Y = np.broadcast_to(Y, (n, hh, ww))
        ax, bx, cx = x0[m][:, None, None], x1[m][:, None, None], x2[m][:, None, None]
        ay, by, cy = y0[m][:, None, None], y1[m][:, None, None], y2[m][:, None, None]
        az, bz, cz = z0[m][:, None, None], z1[m][:, None, None], z2[m][:, None, None]
        d = den[m][:, None, None]
        l0 = ((by - cy) * (X - cx) + (cx - bx) * (Y - cy)) / d
        l1 = ((cy - ay) * (X - cx) + (ax - cx) * (Y - cy)) / d
        l2 = 1.0 - l0 - l1
        cov = (l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6)
        if not cov.any():
            continue
        zz = l0 * az + l1 * bz + l2 * cz
        ii = (Y.astype(np.int64) * Wp + X.astype(np.int64))[cov]
        acc_i.append(ii)
        acc_z.append(zz[cov])
        acc_c.append(np.broadcast_to(cols[m][:, None, None, :], (n, hh, ww, 3))[cov])

    if not acc_i:
        return
    ii = np.concatenate(acc_i)
    zz = np.concatenate(acc_z).astype(np.float32)
    cc = np.concatenate(acc_c)
    order = np.lexsort((-zz, ii))
    si = ii[order]
    first = np.empty(len(si), bool)
    first[0] = True
    np.not_equal(si[1:], si[:-1], out=first[1:])
    take = order[first]
    zf, cf = zbuf.reshape(-1), cbuf.reshape(-1, 3)
    zf[si[first]] = zz[take]
    cf[si[first]] = cc[take]


def shade(pts, tris, rot):
    n = np.cross(pts[tris[:, 1]] - pts[tris[:, 0]], pts[tris[:, 2]] - pts[tris[:, 0]])
    n = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-15)
    nv = n @ rot.T
    L = np.array([-0.30, 0.45, 0.84])
    L /= np.linalg.norm(L)
    lam = np.clip(np.abs(nv @ L), 0, 1)
    base = np.array([0.545, 0.608, 0.700])
    cols = base[None, :] * (0.50 + 0.50 * lam)[:, None]
    return np.clip(cols, 0, 1), np.ones(len(tris), bool), nv


def feature_edges(pts, tris, nv):
    n = len(pts)
    e = np.concatenate([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]])
    e = np.sort(e, axis=1)
    key = e[:, 0].astype(np.int64) * n + e[:, 1]
    order = np.argsort(key, kind='stable')
    k = key[order]
    start = np.r_[0, np.nonzero(k[1:] != k[:-1])[0] + 1]
    count = np.diff(np.r_[start, len(k)])
    tri = order // 3
    strong = np.zeros(len(start), bool)
    strong[count == 1] = True
    strong[count > 2] = True
    two = np.nonzero(count == 2)[0]
    ang = np.degrees(np.arccos(np.clip(
        np.abs(np.sum(nv[tri[start[two]]] * nv[tri[start[two] + 1]], axis=1)), -1, 1)))
    strong[two] = ang > 4.0
    # Keep edges that touch at least one camera-facing triangle: the back-facing
    # ones would read as a see-through wireframe.
    face = nv[tri[start], 2] > 0
    nxt = np.minimum(start + 1, len(tri) - 1)
    face |= nv[tri[nxt], 2] > 0
    return e[order][start], strong, face


def draw_edges(p2, edges, strong, Wp, Hp, zbuf, cbuf, tol, width=2):
    a, b = p2[edges[:, 0]], p2[edges[:, 1]]
    length = np.hypot(b[:, 0] - a[:, 0], b[:, 1] - a[:, 1])
    n = np.clip(np.ceil(length), 1, 900).astype(np.int64)
    order = np.argsort(n, kind='stable')
    starts = np.r_[0, np.cumsum(n[order])[:-1]]
    P = np.empty((int(n.sum()), 3), np.float32)
    C = np.empty((int(n.sum()), 3), np.float32)
    dark = np.array([0.215, 0.255, 0.325], np.float32)
    soft = np.array([0.455, 0.505, 0.575], np.float32)
    for k in np.unique(n):
        m = n == k
        t = (np.arange(int(k)) + 0.5) / k
        idx = order[m]
        g = a[idx][:, None, :] + (b[idx] - a[idx])[:, None, :] * t[None, :, None]
        at = starts[m]
        col = np.where(strong[idx][:, None], dark, soft).astype(np.float32)
        for j in range(int(m.sum())):
            P[at[j]:at[j] + k] = g[j]
            C[at[j]:at[j] + k] = col[j]
    ix = P[:, 0].astype(np.int64)
    iy = P[:, 1].astype(np.int64)
    ok = (ix >= 0) & (ix < Wp) & (iy >= 0) & (iy < Hp)
    P, C, ix, iy = P[ok], C[ok], ix[ok], iy[ok]
    zf, cf = zbuf.reshape(-1), cbuf.reshape(-1, 3)
    idx = iy * Wp + ix
    if tol < 0:
        C2, ix2, iy2 = C, ix, iy
    else:
        vis = P[:, 2] >= zf[idx] - tol
        C2, ix2, iy2 = C[vis], ix[vis], iy[vis]
    for dx in range(width):
        for dy in range(width):
            x2, y2 = ix2 + dx, iy2 + dy
            m = (x2 < Wp) & (y2 < Hp)
            cf[y2[m] * Wp + x2[m]] = C2[m]


def outline(zbuf, thr):
    d = zbuf
    fg = d > -1e29
    m = np.zeros(d.shape, bool)
    dx = np.abs(np.diff(d, axis=1))
    m[:, :-1] = (dx > thr) & fg[:, :-1] & fg[:, 1:]
    m[:, :-1] |= (~fg[:, :-1]) & fg[:, 1:]
    m[:, 1:] |= fg[:, :-1] & (~fg[:, 1:])
    dy = np.abs(np.diff(d, axis=0))
    m[:-1, :] |= (dy > thr) & fg[:-1, :] & fg[1:, :]
    m[:-1, :] |= (~fg[:-1, :]) & fg[1:, :]
    m[1:, :] |= fg[:-1, :] & (~fg[1:, :])
    return m


def write_png(path, img):
    a = (np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8)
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


def render(pts, tris, cam, box, W, H, ss=2, wire=False, bgcol=(0.980, 0.984, 0.990)):
    Wp, Hp = W * ss, H * ss
    q = view(pts, cam)
    X0, Y0, scale = box
    x, y, z = project(q, X0, Y0, scale * ss, Wp, Hp)
    cols, front, nv = shade(pts, tris, cam[2])
    zbuf = np.full((Hp, Wp), -1e30, np.float32)
    cbuf = np.empty((Hp, Wp, 3), np.float32)
    cbuf[:] = bgcol
    t0 = np.nonzero(front)[0]
    raster(x, y, z, tris[t0], cols[t0], Wp, Hp, zbuf, cbuf)
    if wire:
        e, strong, face = feature_edges(pts, tris, nv)
        p2 = np.stack([x, y, z], 1)
        draw_edges(p2, e[face], strong[face], Wp, Hp, zbuf, cbuf, -1, width=2)
    m = outline(zbuf, 0.0035)
    cbuf[m] = np.array([0.20, 0.24, 0.30], np.float32)
    return cbuf.reshape(H, ss, W, ss, 3).mean(axis=(1, 3))


def trim(a, b, pad=16):
    bg = np.array([0.980, 0.984, 0.990], np.float32)
    m = (np.abs(a - bg).max(2) > 0.02) | (np.abs(b - bg).max(2) > 0.02)
    ys, xs = np.nonzero(m)
    y0, y1 = max(0, ys.min() - pad), min(a.shape[0], ys.max() + pad + 1)
    x0, x1 = max(0, xs.min() - pad), min(a.shape[1], xs.max() + pad + 1)
    return a[y0:y1, x0:x1], b[y0:y1, x0:x1]


def pair(ps, ts, pv, tv, cam, box, W, H, wire, name):
    a = render(ps, ts, cam, box, W, H, wire=wire)
    b = render(pv, tv, cam, box, W, H, wire=wire)
    a, b = trim(a, b)
    gap = np.ones((a.shape[0], 14, 3), np.float32) * np.array([0.84, 0.86, 0.90], np.float32)
    write_png(OUT / name, np.concatenate([a, gap, b], axis=1))


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    ident = int(sys.argv[1]) if len(sys.argv) > 1 else 11
    ps, ts = triangles(OUT / f'base{ident}.glb')
    pv, tv = triangles(OUT / f'var{ident}_ngons.glb')
    cam = setup(ps)
    q = view(ps, cam)
    X0 = (q[:, 0].min() + q[:, 0].max()) / 2
    Y0 = (q[:, 1].min() + q[:, 1].max()) / 2
    W, H = 1180, 760
    scale = min(W * 0.94 / max(np.ptp(q[:, 0]), 1e-9), H * 0.94 / max(np.ptp(q[:, 1]), 1e-9))
    pair(ps, ts, pv, tv, cam, (X0, Y0, scale), W, H, False, f'overview{ident}.png')

    def zoom(fx0, fy0, fx1, fy1, name, wire=True, size=(880, 700)):
        w2, h2 = size
        u0, u1 = fx0 * W, fx1 * W
        v0, v1 = fy0 * H, fy1 * H
        cx, cy = (u0 + u1) / 2, (v0 + v1) / 2
        s2 = scale * min(w2 / (u1 - u0), h2 / (v1 - v0)) * 0.96
        nx0 = X0 + (cx - W / 2) / scale
        ny0 = Y0 - (cy - H / 2) / scale
        pair(ps, ts, pv, tv, cam, (nx0, ny0, s2), w2, h2, wire, name)

    zoom(0.30, 0.40, 0.66, 0.575, f'zoom_tube{ident}.png', size=(1040, 520))
    zoom(0.02, 0.19, 0.37, 0.79, f'zoom_body{ident}.png', size=(740, 980))


if __name__ == '__main__':
    main()
