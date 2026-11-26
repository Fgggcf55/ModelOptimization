"""Minimal binary FBX (7400) reader for independent export validation."""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

MAGIC = b"Kaydara FBX Binary  \x00\x1a\x00"


class Node:
    __slots__ = ("name", "props", "children", "offset")

    def __init__(self, name, props, offset):
        self.name = name
        self.props = props
        self.children = []
        self.offset = offset

    def find(self, name):
        return [c for c in self.children if c.name == name]

    def first(self, name):
        found = self.find(name)
        return found[0] if found else None

    def value(self, index=0):
        return self.props[index]

    def __repr__(self):
        return f"<{self.name} props={len(self.props)} children={len(self.children)}>"


def _read_props(data, offset, count):
    props = []
    for _ in range(count):
        kind = data[offset:offset + 1]
        offset += 1
        if kind == b"Y":
            props.append(struct.unpack_from("<h", data, offset)[0]); offset += 2
        elif kind == b"C":
            props.append(bool(data[offset])); offset += 1
        elif kind == b"I":
            props.append(struct.unpack_from("<i", data, offset)[0]); offset += 4
        elif kind == b"F":
            props.append(struct.unpack_from("<f", data, offset)[0]); offset += 4
        elif kind == b"D":
            props.append(struct.unpack_from("<d", data, offset)[0]); offset += 8
        elif kind == b"L":
            props.append(struct.unpack_from("<q", data, offset)[0]); offset += 8
        elif kind in (b"f", b"d", b"l", b"i", b"b"):
            length, encoding, clen = struct.unpack_from("<III", data, offset)
            offset += 12
            payload = data[offset:offset + clen]
            offset += clen
            if encoding == 1:
                payload = zlib.decompress(payload)
            fmt = {b"f": "f", b"d": "d", b"l": "q", b"i": "i", b"b": "?"}[kind]
            props.append(list(struct.unpack_from("<" + fmt * length, payload, 0)))
        elif kind in (b"S", b"R"):
            length = struct.unpack_from("<I", data, offset)[0]
            offset += 4
            payload = data[offset:offset + length]
            offset += length
            props.append(payload.decode("utf-8", "replace") if kind == b"S" else payload)
        else:
            raise ValueError(f"unknown property type {kind!r} at {offset}")
    return props, offset


def _parse_nodes(data, offset, end, parent="<root>"):
    nodes = []
    while offset < end:
        if data[offset:offset + 13] == b"\x00" * 13:
            # the 13 byte null record terminates a node list
            break
        if offset + 13 > len(data):
            break
        end_offset, num_props, prop_len = struct.unpack_from("<III", data, offset)
        name_len = data[offset + 12]
        name = data[offset + 13:offset + 13 + name_len].decode("ascii", "replace")
        try:
            props, after = _read_props(data, offset + 13 + name_len, num_props)
        except ValueError as exc:
            raise ValueError(
                f"{exc} while reading node {name!r} at {offset} "
                f"(end={end_offset}, parent={parent}, parent_end={end})"
            ) from None
        node = Node(name, props, offset)
        child_start = offset + 13 + name_len + prop_len
        if end_offset and child_start < end_offset:
            node.children, _ = _parse_nodes(data, child_start, end_offset, name)
        nodes.append(node)
        if not end_offset:
            break
        offset = end_offset
    return nodes, offset


class FBX:
    def __init__(self, path):
        self.path = Path(path)
        self.raw = self.path.read_bytes()
        if not self.raw.startswith(MAGIC):
            raise ValueError("not a binary FBX file")
        self.version = struct.unpack_from("<I", self.raw, len(MAGIC))[0]
        self.nodes, _ = _parse_nodes(self.raw, len(MAGIC) + 4, len(self.raw))

    def top(self, name):
        return [n for n in self.nodes if n.name == name]

    def objects(self):
        return self.top("Objects")[0] if self.top("Objects") else None

    def of_class(self, cls):
        objs = self.objects()
        if objs is None:
            return []
        return [n for n in objs.children if n.name == cls]

    def geometry(self):
        return self.of_class("Geometry")

    def models(self):
        return self.of_class("Model")

    def polygons(self, geo=None):
        """One list of polygons per geometry; negative index = last corner."""
        out = []
        for g in (self.geometry() if geo is None else [geo]):
            idx_node = g.first("PolygonVertexIndex")
            if idx_node is None or not idx_node.props:
                continue
            raw = idx_node.props[0]
            poly, current = [], []
            for v in raw:
                if v < 0:
                    current.append(-v - 1)
                    poly.append(current)
                    current = []
                else:
                    current.append(v)
            out.append(poly)
        return out

    def counts(self):
        polys = [p for group in self.polygons() for p in group]
        hist = {}
        for p in polys:
            hist[len(p)] = hist.get(len(p), 0) + 1
        return {
            "geometries": len(self.geometry()),
            "models": len(self.models()),
            "polygons": len(polys),
            "quads": hist.get(4, 0),
            "triangles": hist.get(3, 0),
            "ngons": sum(v for k, v in hist.items() if k > 4),
            "side_histogram": hist,
            "engine_triangles": sum(max(len(p) - 2, 0) for p in polys),
        }

    def unit_scale(self):
        settings = self.top("GlobalSettings")
        if not settings:
            return None
        props = settings[0].first("Properties70")
        if props is None:
            return None
        for child in props.children:
            if child.props and child.props[0] == "UnitScaleFactor":
                return child.props[-1]
        return None

    def model_transform(self, model):
        """4x4 from Lcl Translation/Rotation/Scaling; rotation is Rz@Ry@Rx degrees."""
        import math

        t, r, s = [0.0, 0.0, 0.0], [0.0, 0.0, 0.0], [1.0, 1.0, 1.0]
        props = model.first("Properties70")
        if props is not None:
            for child in props.children:
                if not child.props:
                    continue
                key = child.props[0]
                vals = [float(v) for v in child.props[4:7]] if len(child.props) >= 7 else None
                if vals is None:
                    continue
                if key == "Lcl Translation":
                    t = vals
                elif key == "Lcl Rotation":
                    r = vals
                elif key == "Lcl Scaling":
                    s = vals
        rx, ry, rz = (math.radians(v) for v in r)
        cx, sx = math.cos(rx), math.sin(rx)
        cy, sy = math.cos(ry), math.sin(ry)
        cz, sz = math.cos(rz), math.sin(rz)
        mx = [[1, 0, 0], [0, cx, -sx], [0, sx, cx]]
        my = [[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]]
        mz = [[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]]
        rot = [[sum(mz[i][k] * sum(my[k][j] * mx[j][jj] for j in range(3))
                   for k in range(3)) for jj in range(3)] for i in range(3)]
        m = [[rot[i][j] * s[j] for j in range(3)] + [t[i]] for i in range(3)]
        m.append([0.0, 0.0, 0.0, 1.0])
        return m

    def world_bounds(self):
        """Union of geometry vertices placed by the model hierarchy.

        One geometry can be shared by many models (instancing), so every
        (geometry, model) connection is a separate placement.
        """
        conns = self.connections()
        parent_of = {c[1]: c[2] for c in conns}
        geo_ids = {g.props[0] for g in self.geometry()}
        model_ids = {m.props[0] for m in self.models()}
        placements = [(c[1], c[2]) for c in conns
                      if c[0] == "OO" and c[1] in geo_ids and c[2] in model_ids]
        models = {m.props[0]: m for m in self.models()}

        def mul(a, b):
            return [[sum(a[i][k] * b[k][jj] for k in range(4)) for jj in range(4)]
                    for i in range(4)]

        def apply(m, p):
            return [m[i][0] * p[0] + m[i][1] * p[1] + m[i][2] * p[2] + m[i][3]
                    for i in range(3)]

        ident = [[1 if i == k else 0 for k in range(4)] for i in range(4)]
        lo = [float("inf")] * 3
        hi = [float("-inf")] * 3
        boxes = {}
        for gid, mid in placements:
            chain = []
            cur, seen = mid, set()
            while cur in models and cur not in seen:
                seen.add(cur)
                chain.append(models[cur])
                cur = parent_of.get(cur, 0)
            world = ident
            for model in reversed(chain):
                world = mul(world, self.model_transform(model))
            if gid not in boxes:
                geo = next(g for g in self.geometry() if g.props[0] == gid)
                verts = geo.first("Vertices")
                v = verts.props[0] if verts is not None else []
                g_lo = [min(v[i + a] for i in range(0, len(v), 3)) for a in range(3)] if v else [0, 0, 0]
                g_hi = [max(v[i + a] for i in range(0, len(v), 3)) for a in range(3)] if v else [0, 0, 0]
                boxes[gid] = (g_lo, g_hi)
            g_lo, g_hi = boxes[gid]
            for corner in ([x, y, z] for x in (g_lo[0], g_hi[0])
                           for y in (g_lo[1], g_hi[1]) for z in (g_lo[2], g_hi[2])):
                p = apply(world, corner)
                for a in range(3):
                    lo[a] = min(lo[a], p[a])
                    hi[a] = max(hi[a], p[a])
        return lo, hi

    def validate(self):
        problems = []
        if self.version != 7400:
            problems.append(f"version {self.version} (expected 7400)")
        for name in ("GlobalSettings", "Objects", "Connections"):
            if not self.top(name):
                problems.append(f"missing {name} section")
        for g in self.geometry():
            idx = g.first("PolygonVertexIndex")
            verts = g.first("Vertices")
            if idx is None or not idx.props:
                problems.append(f"geometry {g.props[0]} has no PolygonVertexIndex")
                continue
            if verts is not None:
                n = len(verts.props[0]) // 3
                vals = idx.props[0]
                top = max((v for v in vals if v >= 0), default=-1)
                neg = max((-v - 1 for v in vals if v < 0), default=-1)
                if max(top, neg) >= n:
                    problems.append(
                        f"geometry {g.props[0]} index {max(top, neg)} >= {n} vertices"
                    )
            for poly in self.polygons(g):
                if any(len(p) < 3 for p in poly):
                    problems.append(f"geometry {g.props[0]} has a polygon with < 3 corners")
                    break
                if any(len(set(p)) != len(p) for p in poly):
                    problems.append(f"geometry {g.props[0]} has a polygon with a repeated corner")
                    break
        # geometry must be connected to a model, model to the root
        conns = self.connections()
        geo_ids = {g.props[0] for g in self.geometry()}
        model_ids = {m.props[0] for m in self.models()}
        for target in geo_ids:
            if not any(c[1] == target and c[2] in model_ids for c in conns):
                problems.append(f"geometry {target} is not connected to a model")
        for mid in model_ids:
            # connections are (OO, child, parent); parent 0 is the scene root.
            # Nested technical nodes hang off their own model, so walk up.
            parent_of = {c[1]: c[2] for c in conns}
            seen, cur = set(), mid
            while cur in parent_of and cur not in seen:
                seen.add(cur)
                cur = parent_of[cur]
            if cur != 0:
                problems.append(f"model {mid} is not reachable from the scene root")
        return problems

    @staticmethod
    def clean_name(value):
        """FBX binary stores 'Name\\x00\\x01Class'; only the name part is user visible."""
        if isinstance(value, bytes):
            value = value.decode("utf-8", "replace")
        return str(value).split("\x00\x01")[0]

    def node_names(self):
        return [self.clean_name(n.props[1]) for n in self.models() if len(n.props) > 1]

    def connections(self):
        sections = self.top("Connections")
        if not sections:
            return []
        return [
            (c.props[0], c.props[1], c.props[2])
            for c in sections[0].children
            if len(c.props) >= 3
        ]


def open_fbx(path):
    return FBX(path)
