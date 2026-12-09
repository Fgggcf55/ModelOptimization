"""Verify a Blender GLB round trip of the actual polygon FBX display triangles."""
import sys
from pathlib import Path

import bpy
import numpy as np


def triangles():
    result=[]
    for obj in bpy.context.scene.objects:
        if obj.type!="MESH":
            continue
        mesh=obj.data
        mesh.calc_loop_triangles()
        xyz=np.array([tuple(obj.matrix_world@v.co) for v in mesh.vertices])
        result.extend(xyz[[*t.vertices]] for t in mesh.loop_triangles)
    return np.asarray(result)


def compare(source,actual):
    assert source.shape==actual.shape, (source.shape,actual.shape)
    centers=actual.mean(axis=1)
    used=np.zeros(len(actual),dtype=bool)
    worst=0.
    for triangle in source:
        near=np.flatnonzero((~used)&(np.linalg.norm(centers-triangle.mean(axis=0),axis=1)<1e-5))
        assert len(near), "GLB centroid does not match the FBX"
        offsets=[(np.linalg.norm(np.roll(actual[near],shift,axis=1)-triangle,axis=2).max(axis=1),shift)
                 for shift in range(3)]
        delta,index=min((float(dist[j]),int(near[j])) for dist,_ in offsets for j in range(len(near)))
        assert delta<1e-5, "GLB triangle position or winding differs"
        used[index]=True
        worst=max(worst,delta)
    assert used.all()
    return worst


if __name__=="__main__":
    source,dest=map(Path,sys.argv[sys.argv.index("--")+1:])
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=str(source.resolve()))
    before=triangles()
    bpy.ops.export_scene.gltf(filepath=str(dest.resolve()),export_format="GLB")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(dest.resolve()))
    worst=compare(before,triangles())
    print(f"FBX → GLB → Blender: {len(before)} oriented world-space triangles, "
          f"maximum matched vertex drift {worst*1000:.6f} mm")
