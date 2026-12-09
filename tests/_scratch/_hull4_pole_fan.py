"""Inspect actual incident polygon edges and render a physical view of the Hull4 pole."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np
from matplotlib import pyplot as plt
from matplotlib.collections import LineCollection

import _r196_trim_grid as grid
from _r200_hull4_compare import ORACLE, read_back
from fbx_tools import FBX
from wire_diff import read


def fbx_face(path, face, count):
    rings = read_back(path)
    indices, = FBX(path).polygons()
    start = len(rings) - (26 - face) * count
    return rings[start:start + count], indices[start:start + count]


def pole_rays(rings, indices, pole):
    incident = Counter()
    coordinates = {}
    pole_ids = set()
    for ring, poly in zip(rings, indices, strict=True):
        corners = np.flatnonzero(np.linalg.norm(ring - pole, axis=1) < 1e-3)
        if not len(corners):
            continue
        assert len(corners) == 1
        j, = corners
        pole_ids.add(poly[j])
        for k in (j - 1, (j + 1) % len(poly)):
            incident[poly[k]] += 1
            coordinates[poly[k]] = ring[k] - ring[j]
    assert len(pole_ids) == 1
    assert list(incident.values()).count(1) == 2
    assert max(incident.values()) <= 2
    vectors = np.array([coordinates[k] for k, uses in incident.items() if uses == 2]).reshape(-1, 3)
    return vectors / np.linalg.norm(vectors, axis=1)[:, None]


def inspect(before, after, count, output, labels=("R208", "R209"), prior_count=None):
    vertices, polygons = read(ORACLE / "hull4_moi.obj")
    vertices = vertices[:, [0, 2, 1]] * [1, -1, 1]
    owners = json.loads((ORACLE / "moi_owner.json").read_text())["owner"]
    fig, axes = plt.subplots(2, 2, figsize=(11, 6.2), layout="constrained", sharex=True, sharey=True)
    fig.suptitle("Hull4  /  CAD face 24  /  Physical polygon edges at the tip")
    for face in (24, 25):
        surface, bounds, *_ = grid.faces[face - 1]
        u0, u1, v0, v1 = bounds
        mid_v = (v0 + v1) / 2
        pole = np.array(surface.Value(u1, mid_v).Coord())
        indices = [p for p, owner in zip(polygons, owners, strict=True) if owner + 1 == face]
        ref = [vertices[p] for p in indices]
        ref_dirs = pole_rays(ref, indices, pole)
        cases = zip(labels, (before, after), (prior_count or count, count), strict=True)
        for row, (label, path, face_count) in enumerate(cases):
            actual, idx = fbx_face(path, face, face_count)
            dirs = pole_rays(actual, idx, pole)
            print(f"face {face} {label} inner edges incident at pole: MoI {len(ref_dirs)}, FBX {len(dirs)}")
            if len(dirs) and len(ref_dirs):
                angles = np.degrees(np.arccos(np.clip(ref_dirs @ dirs.T, -1, 1)))
                print("Largest nearest-ray angle, MoI->FBX / FBX->MoI (degrees):",
                      round(angles.min(axis=1).max(), 3), round(angles.min(axis=0).max(), 3))
            if face != 24:
                continue
            iso, a, b = grid.C._iso(surface, bounds, 0, 0.5)
            n = grid.C._axis_count(surface, bounds, 0, grid.policy, 232492)
            start = grid.C._parameters(iso, n, a, b)[-2]
            along = pole - surface.Value(start, mid_v).Coord()
            length = np.linalg.norm(along)
            along /= length
            across = np.subtract(surface.Value(start, v1).Coord(), surface.Value(start, v0).Coord())
            across -= along * (along @ across)
            across /= np.linalg.norm(across)
            frame = np.stack([along, across], axis=1)
            for ax, title, rings, color in zip(axes[row], ("MoI OBJ", f"ForgeBridge {label} FBX"),
                                                (ref, actual), ("#234e75", "#185c50"), strict=True):
                lines = [(np.vstack([r, r[0]]) - pole) @ frame for r in rings]
                ax.add_collection(LineCollection(lines, colors=color, linewidths=1))
                ax.set(xlim=(-length, 0.04*length), ylim=(-0.38*length, 0.38*length),
                       title=title, aspect="equal")
            axes[row, 0].set_ylabel(f"{label}  /  mm")
    for ax in axes[-1]:
        ax.set_xlabel("Distance along tip axis (mm)")
    fig.savefig(output, dpi=180)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("count", type=int, help="current polygon count on each target face")
    parser.add_argument("png", type=Path)
    parser.add_argument("--prior-count", type=int, help="previous polygon count per target face")
    parser.add_argument("--labels", nargs=2, default=("R208", "R209"))
    args = parser.parse_args()
    inspect(args.before, args.after, args.count, args.png, args.labels, args.prior_count)
