import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fbx_tools import open_fbx
from glb_tools import GLB

run = Path(r"D:\三库\开发库\Moi控制\_fb_verify")
fbx_path = run / "assembly-final.fbx"
f = open_fbx(fbx_path)
print("FBX version:", f.version)
print("FBX top:", [n.name for n in f.nodes][:12])
print("FBX counts:", f.counts())
print("FBX unit:", f.unit_scale())
print("FBX problems:", f.validate())
print("FBX models:", f.node_names())
print("FBX connections:", len(f.connections()))

for glb_path in sorted(run.glob("work/*.glb")) + sorted(run.glob("**/*.glb"))[:3]:
    g = GLB(glb_path)
    print("\nGLB", glb_path.name, "version", g.version, "tris", g.triangle_count(),
          "verts", g.vertex_count())
    print("  problems:", g.validate())
    print("  extras:", g.extras())
    print("  bounds:", g.bounds())
    print("  nodes:", [(n["name"], n["mesh"], n["depth"]) for n in g.node_tree()])
