"""Score the internal wires of the last coarse U column in a read-back Hull4 FBX."""
import argparse
from pathlib import Path

import numpy as np

import _r196_trim_grid as grid
from _r200_hull4_compare import read_back


def clipped_wires(wires, low_u):
    result = []
    for a, b in wires:
        if max(a[0], b[0]) <= low_u:
            continue
        if min(a[0], b[0]) < low_u:
            cross = a + (b - a) * ((low_u - a[0]) / (b[0] - a[0]))
            a, b = (cross, b) if a[0] < low_u else (a, cross)
        result.append((a, b))
    return np.asarray(result)


def score(path, counts):
    detail = {}
    rings = read_back(path)
    offset = len(rings) - sum(counts)
    assert offset >= 0
    for face, count in zip((24, 25), counts, strict=True):
        surface, bounds, *_ = grid.faces[face - 1]
        curve, lo, hi = grid.C._iso(surface, bounds, 0, 0.5)
        n = grid.C._axis_count(surface, bounds, 0, grid.policy, 232492)
        low_u = (grid.C._parameters(curve, n, lo, hi)[-2] - lo) / (hi - lo)
        polygons = rings[offset:offset + count]
        vertices, inverse = np.unique(np.concatenate(polygons), axis=0, return_inverse=True)
        uv, = grid.C._surface_uv(surface, bounds, [vertices])
        cuts = np.cumsum([len(poly) for poly in polygons[:-1]])
        actual_uv = np.split(np.asarray(uv)[inverse], cuts)
        reference_uv = grid.reference(face)
        detail[face] = (low_u, bounds, reference_uv, actual_uv)
        actual = grid.inner_segments(actual_uv, bounds)
        reference = grid.inner_segments(reference_uv, bounds)
        for label, source, target in (("MoI->FBX", reference, actual), ("FBX->MoI", actual, reference)):
            tip = clipped_wires(source, low_u)
            dx, dy = np.abs(tip[:, 1] - tip[:, 0]).T
            vertical = dx <= np.tan(np.radians(5)) * dy
            vertical_score = grid.covered(tip[vertical], target) if vertical.any() else float("nan")
            print(f"face {face} U >= {low_u:.5f} {label}: all {grid.covered(tip, target):.4%}, "
                  f"vertical {vertical_score:.4%}")
        offset += count
    return detail


def plot_tip(path, before, after, labels=("R207", "R208")):
    from matplotlib import pyplot as plt
    from matplotlib.collections import LineCollection

    fig, axes = plt.subplots(2, 2, figsize=(9, 7), layout="constrained", sharex=True, sharey=True)
    fig.suptitle("Hull4  /  CAD face 24  /  Last coarse U column", fontsize=16)
    for row, (label, detail) in enumerate(zip(labels, (before, after), strict=True)):
        low_u, bounds, reference_uv, actual_uv = detail[24]
        origin = np.asarray(bounds)[[0, 2]]
        scale = np.asarray(bounds)[[1, 3]] - origin
        for ax, title, rings, color in zip(axes[row], ("MoI OBJ", f"ForgeBridge {label} FBX"),
                                            (reference_uv, actual_uv), ("#234e75", "#185c50"), strict=True):
            lines = [(np.vstack([r, r[0]]) - origin) / scale for r in rings]
            ax.add_collection(LineCollection(lines, colors=color, linewidths=1.2))
            ax.set(xlim=(low_u - 0.008, 1.006), ylim=(-0.015, 1.015), title=title)
            ax.spines[["top", "right"]].set_visible(False)
        axes[row, 0].set_ylabel(f"{label}  /  normalized V")
    for ax in axes[-1]:
        ax.set_xlabel("Normalized U")
    fig.savefig(path, dpi=180)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fbx", type=Path)
    parser.add_argument("face_counts", type=int, nargs=2, metavar=("FACE24", "FACE25"))
    previous = parser.add_mutually_exclusive_group()
    previous.add_argument("--compare-r207", type=Path, help="compare R207 and R208")
    previous.add_argument("--compare-r208", type=Path, help="compare R208 and R209")
    previous.add_argument("--compare", type=Path, help="previous FBX with the same face counts")
    parser.add_argument("--labels", nargs=2, help="before/after round labels with --compare")
    parser.add_argument("--png", type=Path)
    args = parser.parse_args()
    if bool(args.compare) != bool(args.labels):
        parser.error("--compare requires --labels BEFORE AFTER")
    prior = args.compare_r207 or args.compare_r208 or args.compare
    labels = ("R208", "R209") if args.compare_r208 else ("R207", "R208")
    labels = args.labels or labels
    if bool(prior) != bool(args.png):
        parser.error("a previous FBX and --png must be supplied together")
    if prior:
        print(labels[0])
        before = score(prior, args.face_counts)
        print(labels[1])
    after = score(args.fbx, args.face_counts)
    if args.png:
        plot_tip(args.png, before, after, labels)
