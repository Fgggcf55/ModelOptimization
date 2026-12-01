"""The same wiring on a 3D part: merge pairs of coplanar triangles back into
quads so the cell grid is visible, then draw it shaded with its edges.

Uses the small paved part from the NAUO1 assembly (100 658 source triangles
paved down to 636), whose GLB runs read grid 256 / grid 32 / grid 32 /
plane 30 / plane 30 / grid 256.
"""
import json
import struct
import sys

import numpy as np

sys.path.insert(0, "tests/_scratch")
import big_render as B

GLB = "D:/moi_capture/_big/desk/parts/b8c75d1c6a5dc0154ffbdff3433acf2111fa845b15c519fcf5e3f9e27e7dc760.glb"


def read_glb(path):
    with open(path, "rb") as f:
        f.read(12)
        n, _ = struct.unpack("<II", f.read(8))
        js = json.loads(f.read(n).decode("utf-8"))
        m, _ = struct.unpack("<II", f.read(8))
        blob = f.read(m)

    def acc(i):
        a = js["accessors"][i]
        bv = js["bufferViews"][a["bufferView"]]
        off = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
        fmt = {5126: np.float32, 5123: np.uint16, 5125: np.uint32}[a["componentType"]]
        width = {"VEC3": 3, "SCALAR": 1}[a["type"]]
        arr = np.frombuffer(blob, fmt, a["count"] * width, off)
        return arr.reshape(-1, 3) if width == 3 else arr

    prim = js["meshes"][0]["primitives"][0]
    return (acc(prim["attributes"]["POSITION"]).astype(np.float64),
            acc(prim["attributes"]["NORMAL"]).astype(np.float64),
            acc(prim["indices"]).reshape(-1, 3),
            prim.get("extras", {}))


def merge(pos, tri, cos_tol=0.9995):
    """Merge two triangles sharing an edge when they are coplanar."""
    n = np.cross(pos[tri[:, 1]] - pos[tri[:, 0]], pos[tri[:, 2]] - pos[tri[:, 0]])
    ln = np.linalg.norm(n, axis=1)
    keep = ln > 1e-12
    n[keep] /= ln[keep, None]

    edge = {}
    for t, (a, b, c) in enumerate(tri):
        for u, v in ((a, b), (b, c), (c, a)):
            key = (min(u, v), max(u, v))
            edge.setdefault(key, []).append(t)

    used = np.zeros(len(tri), bool)
    quads = []
    for key, ts in edge.items():
        if len(ts) != 2:
            continue
        i, j = ts
        if used[i] or used[j] or not keep[i] or not keep[j]:
            continue
        if float(n[i] @ n[j]) < cos_tol:
            continue
        shared = set(key)
        far = [v for v in tri[i] if v not in shared], [v for v in tri[j] if v not in shared]
        if len(far[0]) != 1 or len(far[1]) != 1:
            continue
        u, v = key
        quad = [far[0][0], u, far[1][0], v]
        used[i] = used[j] = True
        quads.append(quad)
    rest = np.nonzero(~used & keep)[0]
    print("merged %d quads, %d triangles left over" % (len(quads), len(rest)))
    return quads, rest


def main():
    pos, nor, tri, extras = read_glb(GLB)
    print("part %d vertices / %d triangles" % (len(pos), len(tri)))
    print("runs", extras.get("forgebridgeCadRuns"))
    quads, rest = merge(pos, tri)
    sides = {}
    for q in quads:
        sides[len(q)] = sides.get(len(q), 0) + 1
    print("polygon sides", sides)
    print("bbox", pos.min(0).round(1), pos.max(0).round(1))


if __name__ == "__main__":
    main()
