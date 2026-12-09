"""Verify oriented FBX loops, then draw Blender's internal diagonals on face 25."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np
from matplotlib import pyplot as plt
from matplotlib.collections import LineCollection

import _hull4_blender_deviation as deviation
from _r200_hull4_compare import ORACLE, read_back
from fbx_tools import FBX
from wire_diff import read


def compare_loops(rings, polygons, count):
    changed = []
    point_map = {}
    for i, (a, b, old, new) in enumerate(zip(*rings, *polygons, strict=True)):
        np.testing.assert_equal(a.shape, b.shape)
        start, = np.flatnonzero(np.linalg.norm(b - a[0], axis=1) < 1e-7)
        np.testing.assert_allclose(a, np.roll(b, -start, axis=0), atol=1e-7, rtol=0)
        for x, y in zip(old, np.roll(new, -start), strict=True):
            assert point_map.setdefault(x, y) == y
        if start:
            changed.append(i)
    assert len(set(point_map.values())) == len(point_map)
    total = len(rings[0])
    assert len(changed) == 2 and total - 2*count <= changed[0] < total - count <= changed[1]
    print(f"{total} oriented loops and control-point connectivity verified; rotated polygons {changed}")
    return changed


def diagonals(path, polygon, ids, ring, blender):
    with TemporaryDirectory() as tmp:
        dump = Path(tmp) / "mesh.npz"
        subprocess.run([blender, "-b", "--python-exit-code", "1", "-P", deviation.__file__,
                        "--", str(path.resolve()), str(dump)], check=True)
        with np.load(dump) as mesh:
            offsets = np.r_[0, np.cumsum(mesh["sizes"])]
            np.testing.assert_array_equal(mesh["ids"][offsets[polygon]:offsets[polygon+1]], ids)
            triangles = mesh["triangles"][mesh["owners"] == polygon]
    edges = Counter(tuple(sorted((i, j))) for tri in triangles for i, j in zip(tri, np.roll(tri, 1)))
    xyz = dict(zip(ids, ring, strict=True))
    return [np.array([xyz[i], xyz[j]]) for (i, j), n in edges.items() if n == 2]


def compare(before, after, output, count, blender):
    files = (before, after)
    rings = [read_back(p) for p in files]
    polygons = [FBX(p).polygons()[0] for p in files]
    _, corner = compare_loops(rings, polygons, count)
    vertices, cells = read(ORACLE / "hull4_moi.obj")
    vertices = vertices[:, [0, 2, 1]] * [1, -1, 1]
    owners = json.loads((ORACLE / "moi_owner.json").read_text())["owner"]
    moi = [vertices[c] for c, owner in zip(cells, owners, strict=True) if owner + 1 == 25]

    ring = rings[1][corner]
    origin = ring.mean(axis=0)
    _, _, basis = np.linalg.svd(ring - origin, full_matrices=False)
    frame = basis[:2].T.copy()
    # The pole starts the new loop. Display it on the right.
    if (ring[0] - origin) @ frame[:, 0] < 0:
        frame[:, 0] *= -1
    projected = (ring - origin) @ frame
    pad = np.ptp(projected[:, 0]) * 0.07
    lo, hi = projected.min(axis=0) - pad, projected.max(axis=0) + pad
    fig, axes = plt.subplots(2, 2, figsize=(11, 5.5), sharex=True, sharey=True, layout="constrained")
    fig.suptitle("Hull4  /  Face 25  /  Merged corner in physical space")
    for row, path in enumerate(files):
        for ax, loops, title, color in zip(axes[row], (moi, rings[row][-count:]),
                                           ("MoI OBJ", f"ForgeBridge R{217+row} FBX"),
                                           ("#234e75", "#185c50"), strict=True):
            lines = [(np.vstack([r, r[0]]) - origin) @ frame for r in loops]
            ax.add_collection(LineCollection(lines, colors=color))
            ax.set(title=title, aspect="equal", xlim=(lo[0], hi[0]), ylim=(lo[1], hi[1]))
            ax.set_axis_off()
        segments = diagonals(path, corner, polygons[row][corner], rings[row][corner], blender)
        assert len(segments) == len(ring) - 3
        axes[row, 1].add_collection(LineCollection([(s-origin) @ frame for s in segments],
                                                   colors="#b65315", linestyles="dashed", linewidths=1.6))
    fig.text(0.5, 0.01, "Solid: editable polygon edges     Dashed: Blender tessellation inside the pentagon",
             ha="center")
    fig.savefig(output, dpi=180)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--count", type=int, default=78)
    parser.add_argument("--blender", default="blender")
    args = parser.parse_args()
    compare(args.before, args.after, args.output, args.count, args.blender)
