"""Choose the loop start of a merged strip using its Blender triangles and CAD probes."""
import argparse
from functools import partial
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import numpy as np


def trial_triangles(path, index, output):
    import bpy

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=str(path))
    mesh, = [obj.data for obj in bpy.context.scene.objects if obj.type == "MESH"]
    ids = list(mesh.polygons[index].vertices)
    mesh.calc_loop_triangles()
    baseline = [[ids.index(v) for v in tri.vertices] for tri in mesh.loop_triangles if tri.polygon_index == index]
    samples = []
    coordinates = [mesh.vertices[v].co.copy() for v in ids]
    for start in range(len(ids)):
        proxy = bpy.data.meshes.new("candidate")
        try:
            loop = list(range(start, len(ids))) + list(range(start))
            proxy.from_pydata(coordinates, [], [loop])
            proxy.update()
            proxy.calc_loop_triangles()
            samples.append([tri.vertices[:] for tri in proxy.loop_triangles])
        finally:
            bpy.data.meshes.remove(proxy)
    np.testing.assert_array_equal(samples[0], baseline)
    np.savez(output, ids=ids, triangles=samples)


def choose_start(face, index, row, points, *, prior, accepts=None):
    from shapely.geometry import Point, Polygon
    import _r196_trim_grid as grid
    from _r220_strip_score import sample_distances

    with TemporaryDirectory() as folder:
        output = Path(folder) / "loops.npz"
        subprocess.run(["blender", "-b", "--python-exit-code", "1", "-P", __file__, "--",
                        str(prior.resolve()), str(index), str(output)], check=True)
        with np.load(output) as trial:
            np.testing.assert_array_equal(trial["ids"], row)
            triangles = trial["triangles"]
    surface, bounds, *_ = grid.faces[face - 1]
    ring = points[row]
    uv, = grid.C._surface_uv(surface, bounds, [ring])
    patch = Polygon(uv)
    u0, v0, u1, v1 = patch.bounds
    ticks = (np.arange(16) + .5) / 16
    probes = [surface.Value(u,v).Coord() for u in u0 + ticks * (u1-u0)
              for v in v0 + ticks * (v1-v0) if patch.covers(Point(u,v))]
    scores = []
    for shift, local in enumerate(triangles):
        distances = sample_distances(ring[local], probes)
        scores.append((max(distances), np.percentile(distances,95), shift))
    peak, p95, best = next(entry for entry in sorted(scores)
                           if accepts is None or accepts(np.roll(row, -entry[2])))
    print(f"Face {face} polygon {index}: CAD-only {len(probes)} probes, {len(scores)} loop starts; "
          f"selected {best}, local peak {scores[0][0]:.4f} -> {peak:.4f} mm, p95 {p95:.4f} mm")
    return np.roll(row, -best)


def main():
    from _r220_boundary_strips import rebuild
    from _r221_sync_curve import run
    from _r223_moi_deviation import compare_reference
    from _r223_quad_diagonal import order_quad
    from _r224_rail_stations import align_rail
    from _r225_normal_stations import check_patches
    from _r226_merge_strips import merge_pair, compare_merge_patch

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("prior", type=Path)
    args = parser.parse_args()
    actual, owners = run(args.output, args.prior, round_number=227, rebuild_face=(10, rebuild),
                         order_quad=order_quad, baseline_positions=align_rail, merge_strips=merge_pair,
                         order_new_strip=partial(choose_start, prior=args.prior), score_faces=(10, 2, 4, 1, 5, 7))
    candidate = args.output / "hull4-r227-ngons.fbx"
    check_patches(actual, owners, (10, 2, 4))
    compare_reference(10, candidate, actual, owners, args.output / "hull4-r227-error.png")
    for n in (21, 41):
        compare_merge_patch(args.prior, candidate, 10, prior_count=1, resolution=n)


if __name__ == "__main__":
    if "--" in sys.argv:
        path, index, output = sys.argv[-3:]
        trial_triangles(Path(path), int(index), Path(output))
    else:
        main()
