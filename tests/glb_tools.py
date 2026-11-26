"""Independent GLB reader used by the test suites (no app code involved)."""
from __future__ import annotations

import json
import struct
from pathlib import Path

COMPONENT = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2),
             5125: ("I", 4), 5126: ("f", 4)}
NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


class GLB:
    def __init__(self, path):
        self.path = Path(path)
        raw = self.path.read_bytes()
        if len(raw) < 12:
            raise ValueError("file too short")
        magic, version, length = struct.unpack_from("<4sII", raw, 0)
        if magic != b"glTF":
            raise ValueError(f"bad magic {magic!r}")
        self.magic, self.version, self.length = magic, version, length
        self.chunks = []
        offset = 12
        while offset < length:
            clen, ctype = struct.unpack_from("<II", raw, offset)
            data = raw[offset + 8: offset + 8 + clen]
            self.chunks.append((ctype, data))
            offset += 8 + clen + ((4 - clen % 4) % 4 if clen % 4 else 0)
        if not self.chunks:
            raise ValueError("no chunks")
        self.json = json.loads(self.chunks[0][1].decode("utf-8"))
        self.bin = self.chunks[1][1] if len(self.chunks) > 1 else b""
        self.raw = raw

    # -- accessors ---------------------------------------------------------
    def accessor(self, index):
        acc = self.json["accessors"][index]
        n = NCOMP[acc["type"]]
        fmt, size = COMPONENT[acc["componentType"]]
        count = acc["count"]
        if "bufferView" not in acc:
            return [0] * (n * count), n, acc
        view = self.json["bufferViews"][acc["bufferView"]]
        base = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
        stride = view.get("byteStride") or n * size
        out = []
        for i in range(count):
            out.extend(struct.unpack_from("<" + fmt * n, self.bin, base + i * stride))
        return out, n, acc

    def positions(self, prim):
        return self.accessor(prim["attributes"]["POSITION"])[0]

    def normals(self, prim):
        if "NORMAL" not in prim["attributes"]:
            return None
        return self.accessor(prim["attributes"]["NORMAL"])[0]

    def indices(self, prim):
        if "indices" not in prim:
            return None
        return [int(v) for v in self.accessor(prim["indices"])[0]]

    # -- summaries ---------------------------------------------------------
    def meshes(self):
        return self.json.get("meshes", [])

    def primitives(self):
        for mi, mesh in enumerate(self.meshes()):
            for pi, prim in enumerate(mesh.get("primitives", [])):
                yield mi, pi, prim

    def triangle_count(self):
        total = 0
        for _, _, prim in self.primitives():
            idx = self.indices(prim)
            if idx is not None:
                total += len(idx) // 3
            else:
                pos = self.positions(prim)
                total += len(pos) // 9
        return total

    def vertex_count(self):
        return sum(len(self.positions(p)) // 3 for _, _, p in self.primitives())

    def bounds(self):
        lo = [float("inf")] * 3
        hi = [float("-inf")] * 3
        for _, _, prim in self.primitives():
            pos = self.positions(prim)
            for k in range(0, len(pos), 3):
                for axis in range(3):
                    v = pos[k + axis]
                    lo[axis] = min(lo[axis], v)
                    hi[axis] = max(hi[axis], v)
        return lo, hi

    def node_matrix(self, node):
        """4x4 row-major matrix for a glTF node (matrix is column-major)."""
        if "matrix" in node:
            m = node["matrix"]
            return [[m[0], m[4], m[8], m[12]],
                    [m[1], m[5], m[9], m[13]],
                    [m[2], m[6], m[10], m[14]],
                    [m[3], m[7], m[11], m[15]]]
        t = node.get("translation", [0, 0, 0])
        q = node.get("rotation", [0, 0, 0, 1])
        s = node.get("scale", [1, 1, 1])
        x, y, z, w = q
        r = [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w), 0],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w), 0],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y), 0],
            [0, 0, 0, 1],
        ]
        for i in range(3):
            for j in range(3):
                r[i][j] *= s[j]
            r[i][3] = t[i]
        return r

    def world_bounds(self):
        """Union of primitive positions transformed by the node hierarchy."""
        j = self.json
        nodes = j.get("nodes", [])
        children = {i: n.get("children", []) for i, n in enumerate(nodes)}
        roots = set(range(len(nodes)))
        for kids in children.values():
            roots.difference_update(kids)

        def mul(a, b):
            return [[sum(a[i][k] * b[k][jj] for k in range(4)) for jj in range(4)]
                    for i in range(4)]

        def apply(m, p):
            return [m[i][0] * p[0] + m[i][1] * p[1] + m[i][2] * p[2] + m[i][3]
                    for i in range(3)]

        lo = [float("inf")] * 3
        hi = [float("-inf")] * 3
        ident = [[1 if i == k else 0 for k in range(4)] for i in range(4)]

        def walk(i, parent):
            m = mul(parent, self.node_matrix(nodes[i]))
            mesh_index = nodes[i].get("mesh")
            if mesh_index is not None:
                for prim in self.meshes()[mesh_index].get("primitives", []):
                    pos = self.positions(prim)
                    for k in range(0, len(pos), 3):
                        world = apply(m, pos[k:k + 3])
                        for a in range(3):
                            lo[a] = min(lo[a], world[a])
                            hi[a] = max(hi[a], world[a])
            for kid in children[i]:
                walk(kid, m)

        for r in sorted(roots):
            walk(r, ident)
        return lo, hi

    def extras(self):
        """primitive-extra keys that the app writes (forgebridgeCad*)."""
        keys = set()
        for _, _, prim in self.primitives():
            keys.update((prim.get("extras") or {}).keys())
        return sorted(keys)

    def nan_free(self):
        for _, _, prim in self.primitives():
            for arr in (self.positions(prim), self.normals(prim) or []):
                for v in arr:
                    if v != v or v in (float("inf"), float("-inf")):
                        return False
        return True

    def validate(self):
        """Structural checks a glTF 2.0 consumer would rely on."""
        problems = []
        if self.version != 2:
            problems.append(f"container version {self.version}")
        if self.length != len(self.raw):
            problems.append(f"declared length {self.length} != file size {len(self.raw)}")
        j = self.json
        for name in ("asset", "scenes", "nodes", "meshes", "accessors", "bufferViews", "buffers"):
            if name not in j:
                problems.append(f"missing top-level {name}")
        if j.get("asset", {}).get("version") != "2.0":
            problems.append(f"asset.version {j.get('asset', {}).get('version')!r}")
        for i, acc in enumerate(j.get("accessors", [])):
            if "min" in acc and acc["type"] == "VEC3":
                if len(acc["min"]) != 3:
                    problems.append(f"accessor {i} min length")
            if acc.get("count", 0) <= 0:
                problems.append(f"accessor {i} empty")
        for i, view in enumerate(j.get("bufferViews", [])):
            buffer = j["buffers"][view["buffer"]]
            end = view.get("byteOffset", 0) + view["byteLength"]
            if "byteLength" in buffer and end > buffer["byteLength"]:
                problems.append(f"bufferView {i} exceeds buffer ({end} > {buffer['byteLength']})")
        for i, mesh in enumerate(j.get("meshes", [])):
            for pi, prim in enumerate(mesh.get("primitives", [])):
                if prim.get("mode", 4) != 4:
                    problems.append(f"mesh {i} prim {pi} mode {prim.get('mode')} not TRIANGLES")
                if "POSITION" not in prim.get("attributes", {}):
                    problems.append(f"mesh {i} prim {pi} has no POSITION")
                idx = prim.get("indices")
                if idx is not None:
                    acc = j["accessors"][idx]
                    pos_count = j["accessors"][prim["attributes"]["POSITION"]]["count"]
                    vals = self.accessor(idx)[0]
                    if vals and (max(vals) >= pos_count or min(vals) < 0):
                        problems.append(f"mesh {i} prim {pi} index out of range")
                    if len(vals) % 3:
                        problems.append(f"mesh {i} prim {pi} index count not divisible by 3")
        for i, node in enumerate(j.get("nodes", [])):
            for key in ("translation", "rotation", "scale", "matrix"):
                if key in node:
                    vals = node[key]
                    if any(v != v for v in vals):
                        problems.append(f"node {i} {key} has NaN")
        return problems

    def node_tree(self):
        j = self.json
        nodes = j.get("nodes", [])
        children = {i: n.get("children", []) for i, n in enumerate(nodes)}
        roots = set(range(len(nodes)))
        for kids in children.values():
            roots.difference_update(kids)
        out = []

        def walk(i, depth, parent):
            node = nodes[i]
            out.append({"index": i, "depth": depth, "parent": parent,
                        "name": node.get("name"), "mesh": node.get("mesh"),
                        "has_matrix": "matrix" in node})
            for kid in children[i]:
                walk(kid, depth + 1, i)

        for r in sorted(roots):
            walk(r, 0, None)
        return out


def scene_of(path):
    return GLB(path)
