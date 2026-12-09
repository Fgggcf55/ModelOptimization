"""Score four strip faces in actual polygon FBXs, including Blender tessellation."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np
from matplotlib import pyplot as plt
from matplotlib.collections import LineCollection
from shapely.geometry import Point

from fbx_tools import FBX
from forgebridge.repair import _distance_to_triangles
import _hull4_blender_deviation as blender
import _r196_trim_grid as grid


def tessellation(path, rings):
    polygons, = FBX(path).polygons()
    xyz = np.empty((max(max(p) for p in polygons) + 1, 3))
    for p, ring in zip(polygons, rings, strict=True):
        xyz[p] = ring
    with TemporaryDirectory() as tmp:
        dump = Path(tmp)/"mesh.npz"
        subprocess.run(["blender", "-b", "--python-exit-code", "1", "-P", blender.__file__,
                        "--", str(path.resolve()), str(dump)], check=True)
        with np.load(dump) as data:
            np.testing.assert_array_equal(data["ids"], np.concatenate(polygons))
            np.testing.assert_array_equal(data["sizes"], list(map(len, polygons)))
            return xyz[data["triangles"]], data["owners"]


def sample_distances(triangles, probes):
    edges = triangles[:,1] - triangles[:,0], triangles[:,2] - triangles[:,0]
    normal = np.cross(*edges)
    sq = np.einsum("ij,ij->i", normal, normal)
    ok = sq > 0
    return [_distance_to_triangles(p, triangles[ok], (edges[0][ok], edges[1][ok]),
                                        normal[ok], sq[ok]) for p in probes]


def compare(files, layouts, labels, output, faces=(10, 1, 5, 7), show_vertices=False):
    meshes = [tessellation(p, rings) for p, rings in zip(files, layouts, strict=True)]
    fig, axes = plt.subplots(len(faces), 2, squeeze=False, figsize=(10, 2.5 * len(faces)), layout="constrained")
    fig.suptitle("Hull4 def 9  /  Editable polygon edges  /  Normalized surface coordinates")
    for row, f in enumerate(faces):
        s, bounds, *_ = grid.faces[f-1]
        s = grid.parametric_surface(f)
        ref = grid.reference(f)
        ref_lines = grid.inner_segments(ref, bounds)
        domain = grid.trim_domain(f)
        stations = (np.arange(21) + .5) / 21
        uv_probes = [(u,v) for u in bounds[0]+stations*(bounds[1]-bounds[0])
                     for v in bounds[2]+stations*(bounds[3]-bounds[2]) if domain.covers(Point(u,v))]
        probes = [s.Value(u,v).Coord() for u,v in uv_probes]
        for path, owners, rings, (tri, poly_ids) in zip(files, labels, layouts, meshes, strict=True):
            group = [ring for ring, o in zip(rings, owners, strict=True) if o+1 == f]
            xyz, inv = np.unique(np.concatenate(group), axis=0, return_inverse=True)
            uv, = grid.C._surface_uv(s, bounds, [xyz])
            actual = np.split(np.asarray(uv)[inv], np.cumsum(list(map(len,group)))[:-1])
            lines = grid.inner_segments(actual, bounds)
            triangles = tri[owners[poly_ids] == f-1]
            distances = sample_distances(triangles, probes)
            print(f"{path.stem} face {f}: MoI {len(ref)}, FBX {len(group)}, "
                  f"MoI->FBX {grid.covered(ref_lines, lines):.4%}, FBX->MoI {grid.covered(lines, ref_lines):.4%}, "
                  f"{len(probes)} CAD samples p95/max {np.percentile(distances,95):.3f}/{max(distances):.3f} mm, "
                  f"peak native UV {np.round(uv_probes[int(np.argmax(distances))], 5)}")
        for ax, polys, name, color in zip(axes[row], (ref, actual), ("MoI", "ForgeBridge FBX"),
                                          ("#234e75","#185c50"), strict=True):
            lines = [(np.vstack([poly,poly[0]])-bounds[::2])/(np.asarray(bounds[1::2])-bounds[::2]) for poly in polys]
            ax.add_collection(LineCollection(lines, colors=color, linewidths=1.15))
            if show_vertices:
                uv = np.unique(np.concatenate(lines), axis=0)
                ax.scatter(*uv.T, s=7, color=color, zorder=3)
            ax.set(xlim=(-.02,1.02),ylim=(-.02,1.02),title=f"{name}  /  Face {f}  /  {len(polys)} polygons")
    fig.savefig(output,dpi=165)
    plt.close(fig)
