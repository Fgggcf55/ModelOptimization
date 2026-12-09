"""Try CAD knot spans at the two Hull4 notches and the bottom edge.

From the repo root: PYTHONPATH=app "$FB_PY" tests/_scratch/_r198_trim_knots.py
An optional output directory receives the two comparison PNGs.
"""

import sys
from functools import partial
from pathlib import Path

import numpy as np
from shapely import get_parts
from shapely.geometry import box

import _r196_trim_grid as trial
from _r197_trim_breaks import plot


def notch_tips(domain):
    """Take the deepest point of each cutout opening onto the upper UV edge."""
    u0, v0, u1, v1 = domain.bounds
    tolerance = 1e-8 * max(u1 - u0, v1 - v0)
    tips = []
    for gap in get_parts(box(u0, v0, u1, v1).difference(domain)):
        left, bottom, right, top = gap.bounds
        if left > u0 + tolerance and right < u1 - tolerance and bottom < v1 - tolerance <= top:
            tips.append(min(gap.exterior.coords, key=lambda uv: uv[1]))
    return sorted(tips, key=lambda uv: uv[1])


def knot_breaks(surf, bounds, axis, base, *, tips):
    spline = surf.BSpline()
    start, end = bounds[2 * axis : 2 * axis + 2]
    knots = np.asarray(list(spline.UKnots() if axis == 0 else spline.VKnots()))
    knots = np.r_[start, knots[(start < knots) & (knots < end)], end]
    base = np.asarray(base, dtype=float)
    result = base.copy()

    if axis == 0:
        used = set()
        for u, _ in tips:
            span = np.searchsorted(knots, u, side="right") - 1
            midpoint = (knots[span] + knots[span + 1]) / 2
            nearest = 1 + np.argmin(abs(base[1:-1] - midpoint))
            if nearest not in used and base[nearest - 1] < midpoint < base[nearest + 1]:
                result[nearest] = midpoint
                used.add(nearest)
    else:
        # Keep the first V span's interval budget and use its first uniform
        # subdivision to move the lowest interior row toward the bottom.
        divisions = np.searchsorted(base, knots[1], side="left")
        if divisions > 1:
            result[1] = start + (knots[1] - start) / divisions

    assert np.all(np.diff(result) > 0)
    assert result[0] == base[0] and result[-1] == base[-1]
    changed = base != result
    print("UV"[axis], "relocated cuts", list(zip(base[changed].tolist(), result[changed].tolist())))
    return result


def notch_rule(face, domain):
    tips = notch_tips(domain)
    assert len(tips) == 2, (face, tips)
    print(face, "CAD notch tips", tips)
    return partial(knot_breaks, tips=tips)


def compare(candidate_label, prepare_rule, *, round_number, folder=None):
    if folder is not None:
        folder.mkdir(parents=True, exist_ok=True)
    improved = True
    for face in (24, 25):
        bounds = trial.faces[face - 1][1]
        domain = trial.trim_domain(face)
        candidates = (
            ("R196: equal arc", None, "#805f48"),
            (candidate_label, prepare_rule(face, domain), "#087665"),
        )
        layouts = []
        for name, rule, color in candidates:
            print(face, name, flush=True)
            _, cells = trial.candidate(face, rule, domain=domain)
            rings = trial.measure(face, domain, cells)
            layouts.append((name, rings, color))

        reference = trial.reference(face)
        reference_wires = trial.inner_segments(reference, bounds)
        scores = []
        for name, rings, _ in layouts:
            wires = trial.inner_segments(rings, bounds)
            score = (trial.covered(reference_wires, wires), trial.covered(wires, reference_wires))
            scores.append(score)
            print(face, name, "reference recall", score[0], "candidate precision", score[1])
        baseline, candidate = scores
        improved &= all(new > old for old, new in zip(baseline, candidate, strict=True))
        if folder is not None:
            plot(
                face, [("MoI OBJ", reference, "#225e8b"), *layouts],
                bounds, folder, round_number=round_number,
            )
    print("Wire comparison:", "advance to seam checks" if improved else "reject candidate")


def run(folder=None):
    compare("R198: knot spans", notch_rule, round_number=198, folder=folder)


if __name__ == "__main__":
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    run(folder)
