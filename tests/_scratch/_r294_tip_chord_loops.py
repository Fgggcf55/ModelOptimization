"""Triangulate the submitted oriented half-rings in Blender's FBX object coordinates."""
import json
from pathlib import Path
import sys

import bpy

path,request,output=map(Path,sys.argv[-3:])
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.fbx(filepath=str(path))
mesh,=[ob.data for ob in bpy.context.scene.objects if ob.type=='MESH']
request=json.loads(request.read_text())
result=[]
for row in request:
    starts=[]
    xyz=[mesh.vertices[k].co.copy() for k in row]
    for shift in range(len(row)):
        proxy=bpy.data.meshes.new('local triangulation')
        try:
            indices=list(range(len(row)))
            proxy.from_pydata(xyz,[],[indices[shift:]+indices[:shift]])
            proxy.update()
            proxy.calc_loop_triangles()
            starts.append([list(t.vertices) for t in proxy.loop_triangles])
        finally:
            bpy.data.meshes.remove(proxy)
    result.append(starts)
output.write_text(json.dumps(result))
