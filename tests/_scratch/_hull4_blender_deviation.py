"""Measure the local CAD deviation on Hull4 faces 24/25 using Blender's FBX tessellation."""
import argparse
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import numpy as np


def import_in_blender(path, output, patch=None):
    import bpy

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=str(path))
    mesh, = [obj.data for obj in bpy.context.scene.objects if obj.type == "MESH"]
    assert not mesh.validate(verbose=True), "Blender needed to repair the mesh"
    mesh.calc_loop_triangles()
    np.savez(output, ids=[v for poly in mesh.polygons for v in poly.vertices],
             sizes=[len(poly.vertices) for poly in mesh.polygons],
             triangles=[list(t.vertices) for t in mesh.loop_triangles],
             owners=[t.polygon_index for t in mesh.loop_triangles])

    if patch is not None:
        from mathutils.bvhtree import BVHTree

        with np.load(patch) as data:
            for i, (first, last) in enumerate(zip(data["cuts"][:-1], data["cuts"][1:], strict=True)):
                probes = data["probes"][i]
                # Use CAD millimetres and a local origin for Blender's float BVH.
                origin = probes.mean(axis=0)
                triangles = [tuple(t.vertices) for t in mesh.loop_triangles if first <= t.polygon_index < last]
                tree = BVHTree.FromPolygons((data["xyz"] - origin).tolist(), triangles, all_triangles=True)
                distances = [tree.find_nearest(point.tolist())[3] for point in probes - origin]
                print(f"CAD face {24+i}: {len(distances)} fixed CAD samples to FBX, "
                      f"maximum {max(distances):.6f} mm")


def measure(path, counts, blender, uv_window=None):
    from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
    from OCP.gp import gp_Pnt
    import _r196_trim_grid as grid
    from _r200_hull4_compare import read_back
    from fbx_tools import FBX

    rings = read_back(path)
    polygons, = FBX(path).polygons()
    xyz = np.empty((max(max(p) for p in polygons) + 1, 3))
    for ids, ring in zip(polygons, rings, strict=True):
        xyz[ids] = ring
    # _r201_seams.prepare appends all face 24 cells, then all face 25 cells.
    first = len(polygons) - sum(counts)
    assert first >= 0 and min(counts) > 0
    with TemporaryDirectory() as tmp:
        output = Path(tmp) / "mesh.npz"
        extra = []
        if uv_window is not None:
            u0, u1, v0, v1 = uv_window
            assert u0 < u1 and v0 < v1
            fractions = (np.arange(21) + 0.5) / 21
            us, vs = u0 + (u1-u0)*fractions, v0 + (v1-v0)*fractions
            probes = [[grid.faces[face-1][0].Value(u, v).Coord() for u in us for v in vs] for face in (24, 25)]
            patch = Path(tmp) / "patch.npz"
            np.savez(patch, xyz=xyz, cuts=np.cumsum([first, *counts]), probes=probes)
            extra.append(str(patch))
        subprocess.run([blender, "-b", "--python-exit-code", "1", "-P", __file__,
                        "--", str(path.resolve()), str(output), *extra], check=True)
        with np.load(output) as mesh:
            np.testing.assert_array_equal(mesh["sizes"], [len(p) for p in polygons])
            np.testing.assert_array_equal(mesh["ids"], np.concatenate(polygons))
            triangles, owners = mesh["triangles"], mesh["owners"]
    for face, count in zip((24, 25), counts, strict=True):
        surface = grid.faces[face-1][0].Surface().Surface()
        tri = xyz[triangles[(owners >= first) & (owners < first+count)]]
        samples = np.vstack([tri.mean(axis=1), ((tri + np.roll(tri, 1, axis=1)) / 2).reshape(-1, 3)])
        distance = []
        window_distances = []
        for point in np.unique(samples, axis=0):
            projection = GeomAPI_ProjectPointOnSurf(gp_Pnt(*point), surface)
            assert projection.NbPoints()
            distance.append(projection.LowerDistance())
            if uv_window is not None:
                u, v = projection.LowerDistanceParameters()
                u0, u1, v0, v1 = uv_window
                if u0 <= u <= u1 and v0 <= v <= v1:
                    window_distances.append(distance[-1])
        print(f"CAD face {face}: {count} polygons, maximum sampled deviation {max(distance):.6f} mm")
        if uv_window is not None:
            assert window_distances, "No tessellation samples project into the UV window"
            print(f"CAD face {face}: {len(window_distances)} samples in UV window, "
                  f"maximum deviation {max(window_distances):.6f} mm")
        first += count


if __name__ == "__main__":
    if "--" in sys.argv and "bpy" in sys.modules:
        import_in_blender(*map(Path, sys.argv[sys.argv.index("--")+1:]))
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("fbx", type=Path)
        parser.add_argument("face_counts", type=int, nargs=2, metavar=("FACE24", "FACE25"))
        parser.add_argument("--blender", default="blender")
        parser.add_argument("--uv-window", type=float, nargs=4, metavar=("UMIN", "UMAX", "VMIN", "VMAX"),
                            help="sample a rectangular window inside both target faces in native UV")
        args = parser.parse_args()
        measure(args.fbx, args.face_counts, args.blender, args.uv_window)
