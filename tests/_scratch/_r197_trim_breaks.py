"""Compare breakpoint placement only, using the round 196 clipper and metrics.

From the repo root: PYTHONPATH=app python tests/_scratch/_r197_trim_breaks.py
Optional first argument: directory for two round-comparison PNGs.
"""

import sys
from pathlib import Path

import _r196_trim_grid as trial
import numpy as np


def angular_breaks(surf, bounds, axis, base):
    # Start from equal arc length. Walk the midline with sixteen samples per
    # original interval; each unit of accumulated turn costs one 12-degree cell.
    base = np.asarray(base, float)
    along = np.interp(
        np.linspace(0, len(base) - 1, 16 * (len(base) - 1) + 1),
        np.arange(len(base)),
        base,
    )
    across = np.full_like(along, np.mean(bounds[2 * (1 - axis) : 2 * (1 - axis) + 2]))
    u, v = (along, across) if axis == 0 else (across, along)
    _, normals = trial.C._surface_points(surf, u, v, False)
    normals = np.asarray(normals, float)
    normals /= np.linalg.norm(normals, axis=1)[:, None]
    turn = np.arctan2(
        np.linalg.norm(np.cross(normals[:-1], normals[1:]), axis=1),
        np.sum(normals[:-1] * normals[1:], axis=1),
    )
    mass = np.hypot(1 / 16, turn / np.deg2rad(trial.policy[0]))
    cumulative = np.r_[0.0, np.cumsum(mass)]
    result = np.interp(np.linspace(0, cumulative[-1], len(base)), cumulative, along)
    assert np.all(np.isfinite(result)) and np.all(np.diff(result) > 0)
    assert result[0] == base[0] and result[-1] == base[-1]
    return result


def plot(face, layouts, bounds, folder, *, round_number=197):
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection

    fig, axes = plt.subplots(3, 1, figsize=(5.6, 8.4), layout="constrained")
    for ax, (name, rings, color) in zip(axes, layouts, strict=True):
        coords = [
            (np.vstack([r, r[0]]) - np.array(bounds)[[0, 2]])
            / (np.array(bounds)[[1, 3]] - np.array(bounds)[[0, 2]])
            for r in rings
        ]
        ax.add_collection(LineCollection(coords, colors=color, linewidths=0.9))
        ax.set(xlim=(-0.02, 1.02), ylim=(-0.02, 1.02))
        ax.set_axis_off()
        ax.set_title(f"{name}  |  {len(rings)} polygons", loc="left", fontsize=12)
    fig.suptitle(f"Hull4   /   Face {face}   /   12 degrees", fontsize=17)
    fig.savefig(folder / f"hull4-face-{face}-r{round_number}.png", dpi=140)
    plt.close(fig)


if __name__ == "__main__":
    improved_on_both_faces = True
    for face in (24, 25):
        b = trial.faces[face - 1][1]
        ref = trial.reference(face)
        target = trial.inner_segments(ref, b)
        layouts = [("MoI OBJ", ref, "#225e8b")]
        scores = []
        for name, rule, color in [
            ("R196: equal arc", None, "#805f48"),
            ("R197: arc + normal turn", angular_breaks, "#087665"),
        ]:
            domain, cells = trial.candidate(face, rule)
            rings = trial.measure(face, domain, cells)
            wires = trial.inner_segments(rings, b)
            recall = trial.covered(target, wires)
            precision = trial.covered(wires, target)
            scores.append((recall, precision))
            print(
                face,
                name,
                "reference recall",
                recall,
                "candidate precision",
                precision,
                flush=True,
            )
            layouts.append((name, rings, color))
        baseline, candidate = scores
        if not all(new > old for old, new in zip(baseline, candidate, strict=True)):
            improved_on_both_faces = False
        if len(sys.argv) > 1:
            folder = Path(sys.argv[1])
            folder.mkdir(parents=True, exist_ok=True)
            plot(face, layouts, b, folder)
    print(
        "Wire comparison:",
        "advance to seam checks" if improved_on_both_faces else "reject candidate",
    )
