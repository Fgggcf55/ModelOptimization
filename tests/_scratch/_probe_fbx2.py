import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fbx_tools as ft

raw = Path(r"D:\三库\开发库\Moi控制\_fb_verify\assembly-final.fbx").read_bytes()
f = ft.FBX.__new__(ft.FBX)
f.path = None
f.raw = raw
f.version = struct.unpack_from("<I", raw, 23)[0]
f.nodes, _ = ft._parse_nodes(raw, 27, len(raw))

objs = f.top("Objects")[0]
print("Objects children:", [(c.name, len(c.props), len(c.children)) for c in objs.children])

for node in objs.children:
    if node.name in ("Geometry", "Model"):
        print(f"\n== {node.name} props={node.props!r}")
        print("   children:", [c.name for c in node.children][:20])
        seg = raw[node.offset:node.offset + 160]
        print("   hex:", seg[:120].hex(" ", 2))
        break

geo = [c for c in objs.children if c.name == "Geometry"][0]
print("\nGeometry children detail:")
for c in geo.children:
    kind = type(c.props[0]).__name__ if c.props else "none"
    n = len(c.props[0]) if c.props and isinstance(c.props[0], list) else ""
    print(f"   {c.name:28s} props={len(c.props)} first={kind} {n}")
