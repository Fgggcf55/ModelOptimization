"""Measure a real MoI OBJ and candidate FBX on the same CAD probe grid."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import numpy as np


def import_obj(path, dump):
    import bpy

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.wm.obj_import(filepath=str(path), use_split_objects=False, use_split_groups=False)
    mesh, = [o.data for o in bpy.context.scene.objects if o.type == "MESH"]
    mesh.calc_loop_triangles()
    np.savez(dump, xyz=[v.co[:] for v in mesh.vertices], ids=[i for p in mesh.polygons for i in p.vertices],
             sizes=[len(p.vertices) for p in mesh.polygons], triangles=[t.vertices[:] for t in mesh.loop_triangles],
             owners=[t.polygon_index for t in mesh.loop_triangles])


def moi_mesh():
    from _r200_hull4_compare import ORACLE
    from wire_diff import read

    path = ORACLE / "hull4_moi.obj"
    vertices, polys = read(path)
    owners = np.asarray(json.loads((ORACLE / "moi_owner.json").read_text())["owner"])
    with TemporaryDirectory() as tmp:
        dump = Path(tmp) / "mesh.npz"
        subprocess.run(["blender", "-b", "--python-exit-code", "1", "-P", __file__, "--",
                        str(path.resolve()), str(dump)], check=True)
        with np.load(dump) as mesh:
            np.testing.assert_array_equal(mesh["sizes"], list(map(len, polys)))
            np.testing.assert_allclose(mesh["xyz"][mesh["ids"]], vertices[np.concatenate(polys)], atol=.0005, rtol=0)
            xyz = mesh["xyz"][:, [0, 2, 1]] * [1, -1, 1]
            return xyz[mesh["triangles"]], owners[mesh["owners"]]


def compare_reference(face, path, actual, owners, output):
    from matplotlib import pyplot as plt
    from matplotlib.collections import LineCollection
    from shapely.geometry import Point
    import _r196_trim_grid as grid
    from _r220_strip_score import tessellation, sample_distances

    surf, bounds, *_ = grid.faces[face-1]
    surf = grid.parametric_surface(face)
    trim = grid.trim_domain(face)
    offset, scale = np.array(bounds[::2]), np.subtract(bounds[1::2], bounds[::2])
    ticks = (np.arange(21) + .5) / 21
    us, vs = np.meshgrid(ticks, ticks)
    uv = np.c_[us.ravel(), vs.ravel()] * scale + offset
    inside = np.array([trim.covers(Point(u,v)) for u,v in uv])
    probes = [surf.Value(u,v).Coord() for u,v in uv[inside]]
    moi_tri, moi_faces = moi_mesh()
    fbx_tri, fbx_polys = tessellation(path, actual)
    fbx_rings = [r for r,o in zip(actual,owners,strict=True) if o+1 == face]
    vertices, inverse = np.unique(np.concatenate(fbx_rings), axis=0, return_inverse=True)
    coords, = grid.C._surface_uv(surf, bounds, [vertices])
    split = np.split(np.asarray(coords)[inverse], np.cumsum(list(map(len,fbx_rings)))[:-1])
    cases = [("MoI OBJ", moi_tri[moi_faces+1 == face], grid.reference(face)),
             ("ForgeBridge FBX", fbx_tri[owners[fbx_polys]+1 == face], split)]
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.6), layout="constrained", sharex=True, sharey=True)
    fields = []
    for name, tri, _ in cases:
        values = np.full(len(uv), np.nan)
        values[inside] = sample_distances(tri, probes)
        fields.append(values)
        print(f"{name}, face {face} CAD samples {len(probes)}, "
              f"P95 / max {np.nanpercentile(values,95):.4f} / {np.nanmax(values):.4f} mm")
    for ax, (name, _, loops), values in zip(axes, cases, fields, strict=True):
        heat = ax.imshow(values.reshape(us.shape), origin="lower", extent=(0,1,0,1),
                         cmap="YlOrRd", interpolation="nearest", vmin=0, vmax=np.nanmax(fields))
        ax.add_collection(LineCollection([(np.vstack((r,r[0]))-offset)/scale for r in loops],
                                         colors="#293b4d", linewidths=1))
        ax.set(title=f"{name}  /  {len(loops)} polygons", xlabel="Normalized U")
    axes[0].set_ylabel("Normalized V")
    fig.suptitle(f"Hull4 face {face}   /   CAD-to-mesh distance")
    fig.colorbar(heat, ax=axes, label="mm", shrink=.85)
    fig.savefig(output,dpi=180)
    plt.close(fig)


if __name__ == "__main__" and "--" in sys.argv:
    import_obj(*map(Path, sys.argv[-2:]))
